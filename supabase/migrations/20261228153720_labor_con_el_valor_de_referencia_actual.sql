-- Una labor usa siempre el valor de referencia actual, sea cual sea su fecha (decisión del dueño, 28/12/2026; cambia
-- RN-29 y RN-17). Antes usaba el que regía en la fecha de la labor y, si era anterior al primero, ese primero: tres
-- rolos picadores del 5 al 7/12, cargados el 26/12, tomaron un precio de US$ 4 que ya se había corregido a US$ 15.
--
--   * Solo para los precios de las labores (`servicio_labor` y `pulverizacion`). Los demás conceptos, igual que antes.
--   * El costo de lo ya cargado no cambia (RN-10): esto vale para lo que se carga desde ahora.

create or replace function app.valor_referencia_vigente(
  p_concepto text, p_fecha date, p_tipo_labor uuid default null, p_cultivo uuid default null,
  p_campana integer default null
) returns table (id uuid, valor numeric)
language sql stable set search_path = ''
as $$
  select v.id, v.valor
  from public.valor_referencia v
  where v.establecimiento_id = app.establecimiento_id()
    and v.concepto = p_concepto
    and v.tipo_labor_id is not distinct from p_tipo_labor
    and v.cultivo_id is not distinct from p_cultivo
    and v.campana_anio is not distinct from p_campana
    and v.archivado_en is null
  order by case when v.concepto in ('servicio_labor', 'pulverizacion') then v.vigente_desde end desc nulls last,
           (v.vigente_desde <= p_fecha) desc,
           case when v.vigente_desde <= p_fecha then v.vigente_desde end desc nulls last,
           v.vigente_desde, v.orden desc
  limit 1
$$;

comment on function app.valor_referencia_vigente(text, date, uuid, uuid, integer) is
  'El valor de referencia que rige. En los precios de las labores, el último cargado, sin mirar la fecha (RN-29, '
  '28/12/2026); en los demás conceptos, el que regía en p_fecha.';

revoke execute on all functions in schema app from public;
