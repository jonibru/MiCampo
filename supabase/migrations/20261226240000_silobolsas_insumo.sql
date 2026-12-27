-- Silobolsas, repuestos y otros como insumos que se compran y se usan (pedido y respuestas del dueño, 26/12/2026;
-- RF-03, RF-04, RF-19, RN-03, RN-14, RN-32, RN-36).
--   * Categoría nueva 'silobolsa': las bolsas vacías que se compran, por unidad. No tiene nada que ver con la tabla
--     silobolsa (el grano guardado): armar una no descuenta bolsas vacías.
--   * 'otro' admite litros, kilos, unidades o metros (unidad nueva 'm'). 'repuesto' sigue por unidad, con tipo y
--     modelo. El resto no cambia: semillas en bolsas y los demás en litros o kilos.
--   * Lo que se cuenta por unidad o por metro no es insumo de una labor (antes, solo los repuestos iban por unidad).
--   * Se puede cargar un uso, que descuenta stock: 'uso_repuesto' (ya existía) para los repuestos y 'uso' para
--     silobolsas y otros. Se anula como cualquier carga.
--   * El nombre distingue: dos repuestos del mismo tipo y modelo con otro nombre conviven (espejo y paragolpes).
--   * Un producto del catálogo no reutiliza uno propio del mismo nombre si es de otra categoría o unidad.
-- No modifica ningún dato: los controles e índices nuevos aceptan todo lo que aceptaban los anteriores. Va antes que
-- el backend.

-- El control «repuesto si y solo si por unidad» no tiene nombre propio: se busca por lo que dice, y si en una tabla no
-- aparece justo uno la migración no aplica nada.
do $$
declare
  v_tabla text;
  v_nombres text[];
begin
  foreach v_tabla in array array['producto', 'catalogo_producto'] loop
    select array_agg(conname) into v_nombres from pg_catalog.pg_constraint
    where conrelid = ('public.' || v_tabla)::regclass and contype = 'c'
      and pg_catalog.pg_get_constraintdef(oid) like '%''repuesto''%'
      and pg_catalog.pg_get_constraintdef(oid) like '%''unidad''%';
    if coalesce(array_length(v_nombres, 1), 0) <> 1 then
      raise exception 'se esperaba un solo control de unidad de repuestos en % y hay %', v_tabla,
        coalesce(v_nombres::text, '0');
    end if;
    execute format('alter table public.%I drop constraint %I', v_tabla, v_nombres[1]);
  end loop;
end
$$;

alter table public.producto
  drop constraint producto_unidad_check,
  add constraint producto_unidad_check check (unidad in ('l', 'kg', 'bolsa', 'unidad', 'm')),
  drop constraint producto_categoria_check,
  add constraint producto_categoria_check check (categoria in
    ('herbicida', 'insecticida', 'fungicida', 'coadyuvante', 'fertilizante', 'semilla', 'silobolsa', 'repuesto', 'otro')),
  add constraint producto_unidad_por_categoria check (
    case
      when categoria in ('repuesto', 'silobolsa') then unidad = 'unidad'
      when categoria = 'otro' then true
      else unidad not in ('unidad', 'm')
    end);

-- En el catálogo, el primer dígito del código indica la categoría: las silobolsas son el 9.
alter table public.catalogo_producto
  drop constraint catalogo_producto_unidad_check,
  add constraint catalogo_producto_unidad_check check (unidad in ('l', 'kg', 'bolsa', 'unidad', 'm')),
  drop constraint catalogo_producto_categoria_check,
  add constraint catalogo_producto_categoria_check check (categoria in
    ('herbicida', 'insecticida', 'fungicida', 'coadyuvante', 'fertilizante', 'semilla', 'silobolsa', 'repuesto', 'otro')),
  add constraint catalogo_producto_unidad_por_categoria check (
    case
      when categoria in ('repuesto', 'silobolsa') then unidad = 'unidad'
      when categoria = 'otro' then true
      else unidad not in ('unidad', 'm')
    end),
  drop constraint catalogo_producto_codigo_categoria_check,
  add constraint catalogo_producto_codigo_categoria_check check (
    codigo between 1001 and 9999 and codigo % 1000 <> 0 and codigo / 1000 = case categoria
      when 'herbicida' then 1 when 'insecticida' then 2 when 'fungicida' then 3 when 'coadyuvante' then 4
      when 'fertilizante' then 5 when 'semilla' then 6 when 'repuesto' then 7 when 'otro' then 8 else 9 end);

-- La misma función de 20261218120000_bolsas_enteras.sql, con un control más: lo que va por unidad o metro (RN-36).
create or replace function app.labor_insumo_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  l public.labor;
  v_codigo text;
  p public.producto;
  v_factor numeric;
begin
  l := app.labor_admite_agregados(new.labor_id);
  select codigo into v_codigo from public.tipo_labor where id = l.tipo_labor_id;
  select * into p from public.producto where id = new.producto_id;
  if not found then
    raise exception 'el producto no existe' using errcode = '22023';
  end if;
  if p.categoria = 'repuesto' then
    raise exception 'los repuestos no son insumos de una labor: se cargan como uso de repuesto' using errcode = '23514';
  end if;
  -- RN-36: silobolsas y «otros» por unidad se compran y suman stock, pero no van al costo de un lote.
  if p.unidad in ('unidad', 'm') then
    raise exception '% se cuenta por %: no es un insumo de una labor', p.nombre,
      case p.unidad when 'm' then 'metro' else 'unidad' end using errcode = '23514';
  end if;
  if p.categoria = 'semilla' and (v_codigo <> 'siembra' or p.cultivo_id is distinct from l.cultivo_id) then
    raise exception 'la semilla % solo se usa en una siembra de su cultivo', p.nombre using errcode = '23514';
  end if;
  if new.dosis_ha is not null and new.cantidad is not null then
    raise exception 'se carga la dosis por ha o la cantidad total, no las dos' using errcode = '23514';
  end if;
  -- RN-14: la unidad del producto. RN-13: las semillas, también en kg o en semillas, se pasan a bolsas.
  if new.unidad = p.unidad then
    v_factor := 1;
  elsif p.unidad = 'bolsa' and new.unidad = 'kg' then
    v_factor := 1 / p.kg_por_bolsa;
  elsif p.unidad = 'bolsa' and new.unidad = 'semilla' and p.semillas_por_bolsa is not null then
    v_factor := 1::numeric / p.semillas_por_bolsa;
  elsif p.unidad = 'bolsa' and new.unidad = 'semilla' then
    raise exception '% no tiene cargadas las semillas por bolsa: cargá la dosis en bolsas o en kg', p.nombre
      using errcode = '23514';
  else
    raise exception '% se carga en %, no en %', p.nombre, p.unidad, new.unidad using errcode = '23514';
  end if;
  if new.dosis_ha is not null then
    new.cantidad := round(new.dosis_ha * l.ha, 3);
  else
    new.dosis_ha := round(new.cantidad / l.ha, 4);
  end if;
  new.cantidad_producto := round(new.cantidad * v_factor, 3);
  -- Las bolsas van enteras: lo que se usa se redondea para arriba (decisión del 17/12/2026).
  if p.unidad = 'bolsa' then
    new.cantidad_producto := ceil(new.cantidad_producto);
  end if;
  if new.cantidad_producto <= 0 then
    raise exception 'la cantidad es demasiado chica' using errcode = '23514';
  end if;
  -- Precio del momento (RN-10): el promedio vigente, el mismo que guarda el movimiento de stock.
  new.precio_unitario_usd := p.precio_promedio_usd;
  new.costo_usd := round(new.cantidad_producto * p.precio_promedio_usd, 2);
  return new;
end
$$;

-- Para saber si dos nombres son el mismo (decisión del 26/12/2026): sin mayúsculas, tildes ni espacios de más, y sin
-- distinguir singular de plural («Espejos Isuzu» y «espejo isuzu»; «luces» y «luz»). Es una clave para comparar, no se
-- guarda ni se muestra. Las palabras con números (medidas y modelos: «9x75», «5075») quedan como están.
create function app.clave_nombre(p_texto text) returns text
language sql immutable set search_path = ''
as $$
  select coalesce(string_agg(
           case when palabra ~ '[0-9]' or length(palabra) < 3 then palabra
                else regexp_replace(regexp_replace(regexp_replace(palabra, 's$', ''), 'e$', ''), 'c$', 'z') end,
           ' ' order by n), '')
  from unnest(string_to_array(app.normalizar(p_texto), ' ')) with ordinality as t(palabra, n)
$$;

-- El nombre distingue a un repuesto (antes solo tipo, modelo y rodado). Y la copia de un producto del catálogo puede
-- convivir con uno propio del mismo nombre si es de otra categoría o unidad; que no se repita un nombre al crear a
-- mano lo sigue controlando la aplicación.
drop index public.producto_repuesto_uk;
create unique index producto_repuesto_uk on public.producto (
  establecimiento_id, tipo_repuesto, app.normalizar(modelo), app.normalizar(rodado), app.normalizar(nombre)
) where categoria = 'repuesto';
drop index public.producto_nombre_uk;
create unique index producto_nombre_uk on public.producto
  (establecimiento_id, lower(nombre), concentracion_pct, formulacion, categoria, unidad) nulls not distinct
  where categoria <> 'repuesto';

-- La de 20261202120000_catalogo_v2.sql, con un cambio: solo reutiliza un producto propio de la misma categoría y
-- unidad (un «Urea» por unidad no es la urea del catálogo: otra unidad y otro IVA), y en los repuestos, del mismo
-- nombre, modelo y rodado.
create or replace function app.producto_desde_catalogo(p_catalogo uuid, p_kg_por_bolsa numeric default null)
returns uuid
language plpgsql set search_path = ''
as $$
declare
  v_id uuid;
  c record;
begin
  select id into v_id from public.producto
  where establecimiento_id = app.establecimiento_id() and catalogo_id = p_catalogo;
  if v_id is not null then
    return v_id;
  end if;
  select * into c from public.catalogo_producto where id = p_catalogo and activo;
  if not found then
    raise exception 'el producto no está en el catálogo' using errcode = '22023';
  end if;
  -- Si el establecimiento ya tiene un producto propio igual, se usa ese: no se crea un duplicado.
  if c.categoria = 'repuesto' then
    select id into v_id from public.producto
    where establecimiento_id = app.establecimiento_id() and categoria = 'repuesto'
      and app.clave_nombre(nombre) = app.clave_nombre(c.nombre)
      and app.clave_nombre(modelo) = app.clave_nombre(c.modelo)
      and app.normalizar(rodado) = app.normalizar(c.rodado)
    order by (tipo_repuesto = c.tipo_repuesto) desc, creado_en limit 1;
  else
    select id into v_id from public.producto
    where establecimiento_id = app.establecimiento_id() and categoria = c.categoria and unidad = c.unidad
      and lower(nombre) = lower(c.nombre)
      and concentracion_pct is not distinct from c.concentracion_pct
      and formulacion is not distinct from c.formulacion;
  end if;
  if v_id is not null then
    return v_id;
  end if;
  insert into public.producto
    (establecimiento_id, catalogo_id, nombre, categoria, unidad, precio_inicial_usd,
     alias, principio_activo, concentracion_pct, formulacion,
     cultivo_id, variedad, kg_por_bolsa, semillas_por_bolsa, tipo_repuesto, modelo, rodado)
  values
    (app.establecimiento_id(), c.id, c.nombre, c.categoria, c.unidad, c.precio_referencia_usd,
     c.alias, c.principio_activo, c.concentracion_pct, c.formulacion,
     c.cultivo_id, c.variedad, case when c.categoria = 'semilla' then coalesce(p_kg_por_bolsa, c.kg_por_bolsa) end,
     c.semillas_por_bolsa, c.tipo_repuesto, c.modelo, c.rodado)
  returning id into v_id;
  return v_id;
end
$$;

-- El uso de una silobolsa o de un «otro»: un movimiento de stock más, con su costo al precio del momento (RN-10).
do $$
declare v_nombres text[];
begin
  select array_agg(conname) into v_nombres from pg_catalog.pg_constraint
  where conrelid = 'public.movimiento_stock'::regclass and contype = 'c'
    and pg_catalog.pg_get_constraintdef(oid) like '%''uso_repuesto''%';
  if coalesce(array_length(v_nombres, 1), 0) <> 2 then
    raise exception 'se esperaban dos controles de movimiento_stock con uso_repuesto y hay %', v_nombres;
  end if;
  execute format('alter table public.movimiento_stock drop constraint %I, drop constraint %I',
                 v_nombres[1], v_nombres[2]);
end
$$;
alter table public.movimiento_stock
  add constraint movimiento_stock_tipo_check check (tipo in ('compra', 'labor', 'uso_repuesto', 'uso', 'ajuste')),
  add constraint movimiento_stock_salida_negativa check (tipo not in ('labor', 'uso_repuesto', 'uso') or cantidad < 0);

-- La de 20261125160000_labores.sql, con el uso de silobolsas y otros.
create or replace function app.movimiento_antes_de_insertar() returns trigger
language plpgsql set search_path = ''
as $$
declare
  v_categoria text;
  v_promedio numeric;
  v_stock numeric;
begin
  if new.tipo = 'compra' and pg_catalog.pg_trigger_depth() < 2 then
    raise exception 'los movimientos de compra se generan solo al cargar la compra' using errcode = '42501';
  end if;
  if new.tipo = 'labor' and pg_catalog.pg_trigger_depth() < 2 then
    raise exception 'los movimientos de labor se generan solo al cargar los insumos de la labor' using errcode = '42501';
  end if;
  select categoria, precio_promedio_usd into v_categoria, v_promedio
  from public.producto where id = new.producto_id;
  if new.tipo = 'uso_repuesto' and v_categoria <> 'repuesto' then
    raise exception 'solo los repuestos se cargan como uso de repuesto' using errcode = '23514';
  end if;
  if new.tipo = 'uso' and v_categoria not in ('silobolsa', 'otro') then
    raise exception 'como uso se cargan las silobolsas y los otros: el resto se usa en una labor' using errcode = '23514';
  end if;
  if new.tipo in ('labor', 'uso_repuesto', 'uso') then
    new.precio_unitario_usd := v_promedio;       -- costo al valor del momento (RN-10)
  elsif new.tipo = 'ajuste' then
    new.precio_unitario_usd := null;             -- un ajuste no tiene precio
  end if;
  select coalesce(sum(cantidad), 0) into v_stock
  from public.movimiento_stock where producto_id = new.producto_id and anulada_en is null;
  new.stock_resultante := v_stock + new.cantidad;
  new.revisar := new.stock_resultante < 0;       -- RN-32: se permite, se avisa y se marca
  return new;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function app.clave_nombre(text) to micampo_app;
