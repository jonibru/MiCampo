-- Sin el chequeo del equipo propio en las pulverizaciones (RN-11; decisión del 15/12/2026, docs/decisiones-15-12.md).
--
-- Una pulverización con dron o avión se rechazaba si el establecimiento no los tenía cargados como propios y no se
-- decía "contratada". Castigaba a quien tiene dron y no lo cargó. Ahora se carga igual, con el precio de referencia de
-- su equipo; la confirmación siempre muestra el equipo.
--
--   * No cambia RF-10: el costo real se sigue cargando solo si la labor fue contratada (salvo carpida y "otra").
--   * `establecimiento.equipos_pulverizacion` queda, pero ya no rige ninguna regla.
--
-- Es la función de 20261217120000_carpida_por_ha.sql sin ese bloque; lo demás es igual.

create or replace function app.labor_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_tipo public.tipo_labor;
  v_ciclo public.ciclo;
  v_tc record;
  v_ref record;
begin
  select * into v_tipo from public.tipo_labor where id = new.tipo_labor_id;
  if v_tipo.codigo = 'otra' and length(btrim(coalesce(new.descripcion, ''))) = 0 then
    raise exception 'una labor "otra" lleva una descripción de lo que se hizo' using errcode = '23514';
  end if;
  if (v_tipo.codigo = 'siembra') <> (new.cultivo_id is not null) then
    raise exception 'el cultivo se indica en la siembra, y solo en la siembra' using errcode = '23514';
  end if;
  if new.personal_propio then
    raise exception 'el personal propio ya no se carga: la carpida se costea por ha y "otra" con un costo dicho'
      using errcode = '23514';
  end if;
  -- RF-10: en las labores con precio por ha, el costo real se carga solo si fue contratada. La carpida manual, no.
  if v_tipo.costeo = 'por_ha' and v_tipo.codigo <> 'carpida' and not new.contratado
     and (new.precio_ha_declarado is not null or new.costo_declarado is not null) then
    raise exception 'el costo real del servicio se carga solo si la labor fue contratada' using errcode = '23514';
  end if;
  -- RN-01: importes en pesos con el tipo de cambio vigente a la fecha de la labor, o el que se diga.
  new.tipo_cambio_fuente := null;
  if new.moneda = 'ARS' then
    if new.tipo_cambio is null then
      select * into v_tc from app.tipo_cambio_vigente(new.fecha);
      if v_tc.id is null then
        raise exception 'no hay tipo de cambio cargado para el %', to_char(new.fecha, 'DD/MM/YYYY')
          using errcode = '23514';
      end if;
      new.tipo_cambio := v_tc.valor;
      new.tipo_cambio_fuente := v_tc.fuente;
    else
      new.tipo_cambio_fuente := 'manual';
    end if;
  elsif new.tipo_cambio is not null then
    raise exception 'el tipo de cambio va solo con importes en pesos' using errcode = '23514';
  end if;

  -- RN-02: el ciclo sale de la fecha. RN-12 y RF-08: como máximo las ha limpias del ciclo.
  new.ciclo_id := app.ciclo_para_labor(new.lote_id, new.fecha, new.cultivo_id);
  select * into v_ciclo from public.ciclo where id = new.ciclo_id;
  if new.ha > v_ciclo.ha_limpias then
    raise exception 'el lote tiene % ha limpias en este ciclo y la labor dice % ha',
      v_ciclo.ha_limpias, new.ha using errcode = '23514', hint = 'ha_de_mas';
  end if;

  -- Precio del servicio por ha: el dicho o el de referencia vigente a la fecha (RN-10, RN-11, RN-29).
  new.valor_referencia_id := null;
  new.precio_servicio_ha_usd := null;
  if new.precio_ha_declarado is not null then
    new.precio_servicio_ha_usd := round(new.precio_ha_declarado / coalesce(new.tipo_cambio, 1), 4);
  elsif new.costo_declarado is null and v_tipo.costeo = 'por_ha' then
    select * into v_ref from app.valor_referencia_vigente(
      case when v_tipo.equipo is null then 'servicio_labor' else 'pulverizacion' end, new.fecha, new.tipo_labor_id);
    new.valor_referencia_id := v_ref.id;
    new.precio_servicio_ha_usd := v_ref.valor;
  end if;
  -- Los costos los completa app.recalcular_costos_labor al terminar de insertar.
  new.costo_servicio_usd := null;
  new.costo_insumos_usd := 0;
  new.costo_total_usd := 0;
  new.costo_total_ha_usd := 0;
  new.costo_incompleto := true;
  return new;
end
$$;

comment on column public.establecimiento.equipos_pulverizacion is
  'Equipos de pulverización propios. Solo informativo desde el 18/12/2026: ya no limita qué labores se cargan (RN-11).';

revoke execute on all functions in schema app from public;
