-- Métricas del bot a partir de su propio registro (pedido del 17/12/2026; RNF-12, HU-09).
--
-- No se registra nada nuevo salvo un paso: 'en_espera', cuando un mensaje queda esperando a que se resuelva otra
-- carga (llegó antes de la pregunta o es otra carga en el medio, RB-22). Hasta ahora eso no dejaba rastro.
-- Lo demás ya está en mensaje_bot (estado, versión del prompt, costo) y evento_bot (cada paso con su detalle).
--
-- Tres vistas, todas por establecimiento (habrá establecimientos de prueba y de producción: se miran por separado):
--   metrica_bot_mensaje   una fila por mensaje recibido: intención, consulta elegida, demora hasta la primera
--                         respuesta, si quedó sin respuesta o en espera.
--   metrica_bot_carga     una fila por conversación de carga (el mensaje con el borrador): cuántas vueltas, si salió
--                         con el primer "Sí", si se trabó, qué campos se corrigieron, si después se anuló o se
--                         corrigió en el panel (el error que pasó el "Sí"), productos nuevos y costo total.
--   metrica_bot_semana    el resumen por establecimiento y semana (lunes a domingo, hora de Argentina).
--
-- Son para el equipo: las lee el administrador por SQL o con backend/herramientas/metricas_bot.py. El backend
-- (micampo_app) no tiene permiso; si un día se muestran en el panel, se concede select y el RLS de las tablas
-- (security_invoker) limita cada establecimiento a lo suyo.

alter table public.evento_bot drop constraint evento_bot_paso_check;
alter table public.evento_bot add constraint evento_bot_paso_check check (paso in (
  'recibido', 'audio_descargado', 'transcripto', 'borrador', 'validacion', 'pregunta',
  'respuesta_usuario', 'confirmado', 'ejecutado', 'error', 'respuesta', 'en_espera'));

create index if not exists evento_bot_mensaje_paso_idx on public.evento_bot (mensaje_id, paso, creado_en);

-- Una fila por mensaje recibido.
-- sin_respuesta: el bot no contestó nada. No cuentan los que no se contestan a propósito (frenados por la pausa o el
-- límite, demorados, los que quedan en espera y los que se están procesando), ni los anteriores al 16/12/2026,
-- cuando las respuestas todavía no quedaban registradas (migración 20261216120000_bot_respuesta).
create view public.metrica_bot_mensaje with (security_invoker = true) as
select
  m.id as mensaje_id,
  m.establecimiento_id,
  m.usuario_id,
  (m.enviado_en at time zone 'America/Argentina/Buenos_Aires')::date as dia,
  date_trunc('week', m.enviado_en at time zone 'America/Argentina/Buenos_Aires')::date as semana,
  m.tipo,
  m.estado,
  m.version_prompt,
  m.borrador ? 'respuesta_a' as es_respuesta,
  b.detalle ->> 'intencion' as intencion,
  b.detalle -> 'eleccion' ->> 'consulta' as consulta,
  r.primera as primera_respuesta_en,
  extract(epoch from r.primera - m.creado_en)::numeric(10, 1) as demora_s,
  r.primera is null
    and m.estado not in ('recibido', 'procesando', 'en_espera')
    and m.frenado_por is null
    and coalesce(m.error, '') not like 'mensaje demorado%'
    and m.creado_en >= timestamptz '2026-12-16 00:00:00-03' as sin_respuesta,
  exists (select 1 from public.evento_bot e where e.mensaje_id = m.id and e.paso = 'en_espera') as estuvo_en_espera,
  m.costo_usd
from public.mensaje_bot m
left join lateral (
  select e.detalle from public.evento_bot e
  where e.mensaje_id = m.id and e.paso = 'borrador'
  order by e.creado_en limit 1) b on true
left join lateral (
  select min(e.creado_en) as primera from public.evento_bot e
  where e.mensaje_id = m.id and e.paso = 'respuesta') r on true
where m.establecimiento_id is not null;

-- Una fila por conversación de carga: el mensaje que armó el borrador con una o más cargas.
--   vueltas            respuestas de la persona a esa carga (el "Sí" incluido).
--   primer_si          se cargó todo y todas las respuestas fueron "Sí": el bot entendió de entrada.
--   trabada            dos o más respuestas sin avance, se venció, o se canceló después de un "no te entendí".
--   anuladas           cargas hechas por esta conversación que después se anularon (con "deshacer" o en el panel).
--   corregidas_panel   cargas hechas por esta conversación que después alguien cambió en el panel (sin contar la
--                      anulación). Con anuladas, es el error que pasó el "Sí".
--   costo_usd          el del mensaje más el de cada respuesta (cada una guarda el suyo).
create view public.metrica_bot_carga with (security_invoker = true) as
select
  m.id as mensaje_id,
  m.establecimiento_id,
  m.usuario_id,
  (m.enviado_en at time zone 'America/Argentina/Buenos_Aires')::date as dia,
  date_trunc('week', m.enviado_en at time zone 'America/Argentina/Buenos_Aires')::date as semana,
  m.tipo,
  m.estado,
  m.version_prompt,
  coalesce(m.transcripcion, m.texto) as texto,
  c.tipos,
  c.cargas,
  c.ejecutadas,
  c.canceladas,
  coalesce(u.vueltas, 0) as vueltas,
  coalesce(u.sin_avance, 0) as sin_avance,
  coalesce(u.correcciones, 0) as correcciones,
  coalesce(u.campos_corregidos, '{}') as campos_corregidos,
  c.ejecutadas = c.cargas and c.ejecutadas > 0 and coalesce(u.no_si, 0) = 0 as primer_si,
  coalesce(u.sin_avance, 0) >= 2 or m.estado = 'vencido' or (c.canceladas > 0 and coalesce(u.sin_avance, 0) >= 1)
    as trabada,
  c.productos_nuevos,
  c.anuladas,
  c.corregidas_panel,
  coalesce(m.costo_usd, 0) + coalesce((select sum(r.costo_usd) from public.mensaje_bot r
                          where r.borrador ->> 'respuesta_a' = m.id::text), 0) as costo_usd,
  extract(epoch from (select max(e.creado_en) from public.evento_bot e where e.mensaje_id = m.id)
                     - m.creado_en)::numeric(10, 1) as duracion_s
from public.mensaje_bot m
cross join lateral (
  select
    array_agg(x ->> 'tipo' order by n) as tipos,
    count(*)::int as cargas,
    count(*) filter (where x ->> 'estado' = 'ejecutada')::int as ejecutadas,
    count(*) filter (where x ->> 'estado' = 'cancelada')::int as canceladas,
    coalesce(sum(jsonb_array_length(jsonb_path_query_array(
      x, '$ ? (@.estado == "ejecutada").datos.insumos[*].nuevo ? (@ != null)'))
      + jsonb_array_length(jsonb_path_query_array(
      x, '$ ? (@.estado == "ejecutada").datos.items[*].nuevo ? (@ != null)'))), 0)::int as productos_nuevos,
    count(*) filter (where x ->> 'estado' = 'ejecutada' and (case x ->> 'tipo'
      when 'lluvia' then exists (select 1 from public.lluvia t
                                 where t.id = (x ->> 'registro_id')::uuid and t.anulada_en is not null)
      when 'labor' then exists (select 1 from public.labor t
                                where t.id = (x ->> 'registro_id')::uuid and t.anulada_en is not null)
      when 'compra' then exists (select 1 from public.compra t
                                 where t.id = (x ->> 'registro_id')::uuid and t.anulada_en is not null)
      when 'combustible' then exists (select 1 from public.combustible t
                                      where t.id = (x ->> 'registro_id')::uuid and t.anulada_en is not null)
      else false end))::int as anuladas,
    count(*) filter (where x ->> 'estado' = 'ejecutada' and exists (
      select 1 from public.auditoria a
      where a.tabla = x ->> 'tipo' and a.registro_id = (x ->> 'registro_id')::uuid
        and a.accion = 'update' and a.origen = 'panel' and a.despues ->> 'anulada_en' is null))::int
      as corregidas_panel
  from jsonb_array_elements(m.borrador -> 'cargas') with ordinality as t(x, n)
) c
left join lateral (
  select
    count(*)::int as vueltas,
    count(*) filter (where e.detalle ->> 'accion' = 'sin_cambios')::int as sin_avance,
    count(*) filter (where e.detalle ->> 'accion' = 'correccion')::int as correcciones,
    count(*) filter (where e.detalle ->> 'accion' is distinct from 'si')::int as no_si,
    array(select distinct k ->> 'campo'
          from public.evento_bot e2, jsonb_array_elements(e2.detalle -> 'cambios') k
          where e2.mensaje_id = m.id and e2.paso = 'respuesta_usuario' and e2.detalle ->> 'accion' = 'correccion'
          order by 1) as campos_corregidos
  from public.evento_bot e
  where e.mensaje_id = m.id and e.paso = 'respuesta_usuario'
) u on true
where m.establecimiento_id is not null
  and jsonb_typeof(m.borrador -> 'cargas') = 'array';

-- El resumen por establecimiento y semana. Demoras en segundos; los porcentajes, sobre las conversaciones de carga.
create view public.metrica_bot_semana with (security_invoker = true) as
with cargas as (
  select establecimiento_id, semana,
         count(*)::int as conversaciones_carga,
         count(*) filter (where ejecutadas > 0)::int as con_carga,
         count(*) filter (where primer_si)::int as primer_si,
         count(*) filter (where trabada)::int as trabadas,
         count(*) filter (where estado = 'vencido')::int as vencidas,
         round(avg(vueltas) filter (where ejecutadas > 0), 2) as vueltas_promedio,
         sum(correcciones)::int as correcciones,
         sum(anuladas)::int as anuladas,
         sum(corregidas_panel)::int as corregidas_panel,
         sum(productos_nuevos)::int as productos_nuevos,
         round(sum(costo_usd) / nullif(sum(ejecutadas), 0), 5) as costo_por_carga_usd
  from public.metrica_bot_carga
  group by establecimiento_id, semana
), mensajes as (
  select establecimiento_id, semana,
         count(*)::int as mensajes,
         count(*) filter (where tipo = 'audio')::int as audios,
         count(*) filter (where intencion = 'consulta')::int as consultas,
         count(*) filter (where consulta = 'no_disponible')::int as no_disponibles,
         count(*) filter (where estado = 'fuera_de_tema')::int as fuera_de_tema,
         count(*) filter (where estado = 'error')::int as errores,
         count(*) filter (where estuvo_en_espera)::int as en_espera,
         count(*) filter (where sin_respuesta)::int as sin_respuesta,
         percentile_cont(0.5) within group (order by demora_s)::numeric(10, 1) as demora_mediana_s,
         percentile_cont(0.95) within group (order by demora_s)::numeric(10, 1) as demora_p95_s,
         round(sum(costo_usd), 5) as costo_usd
  from public.metrica_bot_mensaje
  group by establecimiento_id, semana
)
select
  coalesce(m.establecimiento_id, c.establecimiento_id) as establecimiento_id,
  est.nombre as establecimiento,
  coalesce(m.semana, c.semana) as semana,
  coalesce(m.mensajes, 0) as mensajes,
  coalesce(m.audios, 0) as audios,
  coalesce(c.conversaciones_carga, 0) as conversaciones_carga,
  coalesce(c.con_carga, 0) as con_carga,
  coalesce(c.primer_si, 0) as primer_si,
  round(100.0 * c.primer_si / nullif(c.con_carga, 0), 1) as pct_primer_si,
  coalesce(c.trabadas, 0) as trabadas,
  round(100.0 * c.trabadas / nullif(c.conversaciones_carga, 0), 1) as pct_trabadas,
  coalesce(c.vencidas, 0) as vencidas,
  c.vueltas_promedio,
  coalesce(c.correcciones, 0) as correcciones,
  coalesce(c.anuladas, 0) as anuladas,
  coalesce(c.corregidas_panel, 0) as corregidas_panel,
  coalesce(c.productos_nuevos, 0) as productos_nuevos,
  coalesce(m.consultas, 0) as consultas,
  coalesce(m.no_disponibles, 0) as no_disponibles,
  coalesce(m.fuera_de_tema, 0) as fuera_de_tema,
  coalesce(m.errores, 0) as errores,
  coalesce(m.en_espera, 0) as en_espera,
  coalesce(m.sin_respuesta, 0) as sin_respuesta,
  m.demora_mediana_s,
  m.demora_p95_s,
  m.costo_usd,
  c.costo_por_carga_usd
from mensajes m
full join cargas c on c.establecimiento_id = m.establecimiento_id and c.semana = m.semana
join public.establecimiento est on est.id = coalesce(m.establecimiento_id, c.establecimiento_id);

-- Solo el administrador: ni el backend, ni anon, ni authenticated.
revoke all on public.metrica_bot_mensaje, public.metrica_bot_carga, public.metrica_bot_semana from public;
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    revoke all on public.metrica_bot_mensaje, public.metrica_bot_carga, public.metrica_bot_semana
      from anon, authenticated;
  end if;
  revoke all on public.metrica_bot_mensaje, public.metrica_bot_carga, public.metrica_bot_semana from micampo_app;
end
$$;
