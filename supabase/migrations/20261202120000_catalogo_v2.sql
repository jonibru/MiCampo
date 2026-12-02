-- Catálogo y productos según las decisiones del 1/12/2026 (RN-13, RN-14, RN-30, RF-03, RF-36, RB-26).
--   * Código numérico estable por producto del catálogo; el primer dígito indica la categoría.
--   * Nombre sin la concentración; la concentración es un número aparte (opcional) y hay formulación.
--     Lo que no se repite es nombre + concentración + formulación.
--   * Alias como lista (marcas o como lo nombra el productor), en el catálogo y en los productos.
--   * Semillas: variedad y semillas por bolsa (maíz y girasol), además del peso por bolsa.
--   * Cultivos con código (1 soja ... 7 algodón) y precio por defecto del grano (valúa la semilla de uso propio).
--   * Siembra con la densidad en semillas/ha (RN-13).

-- Cultivos ------------------------------------------------------------------------------------

alter table public.cultivo
  add column codigo smallint,
  add column precio_defecto_usd_t numeric(12, 2) check (precio_defecto_usd_t is null or precio_defecto_usd_t > 0);

update public.cultivo set codigo = v.codigo, precio_defecto_usd_t = v.precio
from (values ('Soja', 1, 371.10), ('Maíz', 2, 196.60), ('Trigo', 3, 229.91), ('Girasol', 4, 439.71),
             ('Sorgo', 5, null), ('Cebada', 6, null), ('Algodón', 7, null)) as v (nombre, codigo, precio)
where cultivo.nombre = v.nombre;

alter table public.cultivo
  alter column codigo set not null,
  add constraint cultivo_codigo_key unique (codigo),
  add constraint cultivo_codigo_check check (codigo > 0);

-- Formulación y nombre visible -----------------------------------------------------------------

-- Nombre que se muestra en el panel y el bot: nombre + concentración ("Glifosato 66%").
-- La formulación se agrega donde hace falta distinguir dos productos iguales (ver buscar_productos).
create function app.nombre_visible(p_nombre text, p_concentracion numeric)
returns text
language sql immutable set search_path = ''
as $$
  select p_nombre || coalesce(' ' || replace(trim_scale(p_concentracion)::text, '.', ',') || '%', '')
$$;

-- Catálogo base ---------------------------------------------------------------------------------

alter table public.catalogo_producto drop constraint catalogo_producto_nombre_key;

alter table public.catalogo_producto
  alter column concentracion type numeric(6, 3) using
    nullif(regexp_replace(replace(concentracion, ',', '.'), '[^0-9.]', '', 'g'), '')::numeric;
alter table public.catalogo_producto rename column concentracion to concentracion_pct;

alter table public.catalogo_producto
  add column codigo integer,
  add column alias text[] not null default '{}',
  add column formulacion text check (formulacion in ('liquido', 'solido')),
  add column variedad text,
  add column semillas_por_bolsa integer check (semillas_por_bolsa is null or semillas_por_bolsa > 0),
  add constraint catalogo_producto_concentracion_check
    check (concentracion_pct is null or (concentracion_pct > 0 and concentracion_pct <= 100)),
  add constraint catalogo_producto_semilla_check
    check (categoria = 'semilla' or (variedad is null and semillas_por_bolsa is null));

-- Un catálogo cargado antes de esta migración no tiene códigos: se le asignan en orden de nombre,
-- respetando el dígito de la categoría. En la nube el catálogo todavía está vacío.
update public.catalogo_producto c
set codigo = v.codigo
from (
  select id,
         case categoria when 'herbicida' then 1 when 'insecticida' then 2 when 'fungicida' then 3
                        when 'coadyuvante' then 4 when 'fertilizante' then 5 when 'semilla' then 6
                        when 'repuesto' then 7 else 8 end * 1000
         + row_number() over (partition by categoria order by nombre) as codigo
  from public.catalogo_producto
) v
where c.id = v.id;

alter table public.catalogo_producto
  alter column codigo set not null,
  add constraint catalogo_producto_codigo_key unique (codigo),
  add constraint catalogo_producto_codigo_categoria_check check (
    codigo between 1001 and 8999 and codigo % 1000 <> 0 and codigo / 1000 = case categoria
      when 'herbicida' then 1 when 'insecticida' then 2 when 'fungicida' then 3 when 'coadyuvante' then 4
      when 'fertilizante' then 5 when 'semilla' then 6 when 'repuesto' then 7 else 8 end);

-- Insumos: lo que no se repite es nombre + concentración + formulación. Repuestos: tipo + modelo + rodado.
create unique index catalogo_producto_identidad_uk on public.catalogo_producto
  (lower(nombre), concentracion_pct, formulacion) nulls not distinct where categoria <> 'repuesto';
create unique index catalogo_producto_repuesto_uk on public.catalogo_producto
  (tipo_repuesto, app.normalizar(modelo), app.normalizar(rodado)) nulls not distinct where categoria = 'repuesto';

-- Productos del establecimiento ---------------------------------------------------------------

alter table public.producto
  add column alias text[] not null default '{}',
  add column principio_activo text,
  add column concentracion_pct numeric(6, 3)
    check (concentracion_pct is null or (concentracion_pct > 0 and concentracion_pct <= 100)),
  add column formulacion text check (formulacion in ('liquido', 'solido')),
  add column semillas_por_bolsa integer check (semillas_por_bolsa is null or semillas_por_bolsa > 0),
  add constraint producto_semillas_solo_en_semillas_check check (categoria = 'semilla' or semillas_por_bolsa is null);

-- Dos concentraciones o formulaciones del mismo producto son productos distintos (RF-07).
drop index public.producto_nombre_uk;
create unique index producto_nombre_uk on public.producto
  (establecimiento_id, lower(nombre), concentracion_pct, formulacion) nulls not distinct where categoria <> 'repuesto';

grant insert (alias, principio_activo, concentracion_pct, formulacion, semillas_por_bolsa)
  on public.producto to micampo_app;
grant update (alias) on public.producto to micampo_app;

-- Al usar un producto del catálogo por primera vez, la copia del establecimiento lleva todos sus datos.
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
  -- Si el establecimiento ya tiene un producto propio igual (mismo nombre, concentración y formulación),
  -- se usa ese: no se crea un duplicado.
  if c.categoria <> 'repuesto' then
    select id into v_id from public.producto
    where establecimiento_id = app.establecimiento_id() and categoria <> 'repuesto'
      and lower(nombre) = lower(c.nombre)
      and concentracion_pct is not distinct from c.concentracion_pct
      and formulacion is not distinct from c.formulacion;
    if v_id is not null then
      return v_id;
    end if;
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

-- Búsqueda por nombre o alias (RB-19, RB-26, RB-28). Devuelve el nombre visible, con la formulación
-- solo si hace falta para distinguir dos resultados. El precio (el promedio del establecimiento o, para el
-- catálogo, su precio de referencia) sale solo si el rol puede ver costos: RB-26 lo oculta al encargado
-- que no tiene los costos habilitados (RB-18).
drop function app.buscar_productos(text, text, int);
create function app.buscar_productos(p_texto text, p_categoria text default null, p_limite int default 5)
returns table (producto_id uuid, catalogo_id uuid, origen text, nombre text, nombre_visible text,
               categoria text, unidad text, concentracion_pct numeric, formulacion text,
               tipo_repuesto text, modelo text, rodado text, precio_usd numeric, similitud real)
language sql stable set search_path = ''
as $$
  with candidatos as (
    select p.id as producto_id, p.catalogo_id, 'propio'::text as origen, p.nombre, p.categoria, p.unidad,
           p.concentracion_pct, p.formulacion, p.alias, p.tipo_repuesto, p.modelo, p.rodado,
           p.precio_promedio_usd as precio
    from public.producto p
    where p.establecimiento_id = app.establecimiento_id() and p.activo
    union all
    select null, c.id, 'catalogo', c.nombre, c.categoria, c.unidad, c.concentracion_pct, c.formulacion,
           c.alias, c.tipo_repuesto, c.modelo, c.rodado, c.precio_referencia_usd
    from public.catalogo_producto c
    where c.activo and not exists (
      select 1 from public.producto p
      where p.establecimiento_id = app.establecimiento_id()
        and (p.catalogo_id = c.id
             or (c.categoria <> 'repuesto' and p.categoria <> 'repuesto' and lower(p.nombre) = lower(c.nombre)
                 and p.concentracion_pct is not distinct from c.concentracion_pct
                 and p.formulacion is not distinct from c.formulacion)))
  ),
  puntuados as (
    select c.*,
           greatest(
             extensions.similarity(app.normalizar(c.nombre), app.normalizar(p_texto)),
             extensions.similarity(app.normalizar(app.nombre_visible(c.nombre, c.concentracion_pct)), app.normalizar(p_texto)),
             extensions.similarity(app.normalizar(concat_ws(' ', c.nombre, c.modelo, c.rodado)), app.normalizar(p_texto)),
             extensions.similarity(app.normalizar(concat_ws(' ', c.tipo_repuesto, c.modelo, c.rodado)), app.normalizar(p_texto)),
             coalesce((select max(case when app.normalizar(a) = app.normalizar(p_texto) then 1::real
                                       else extensions.similarity(app.normalizar(a), app.normalizar(p_texto)) end)
                       from unnest(c.alias) a), 0)
           ) as similitud
    from candidatos c
    where p_categoria is null or c.categoria = p_categoria
  ),
  elegidos as (
    select * from puntuados
    order by similitud desc, origen desc, nombre
    limit greatest(p_limite, 1)
  )
  select producto_id, catalogo_id, origen, nombre,
         app.nombre_visible(nombre, concentracion_pct)
           || case when count(*) over (partition by lower(nombre), concentracion_pct) > 1 and formulacion is not null
                   then ' ' || case formulacion when 'liquido' then 'líquido' else 'sólido' end else '' end,
         categoria, unidad, concentracion_pct, formulacion, tipo_repuesto, modelo, rodado,
         case when app.visibilidad() <> 'sin_costos' then precio end,
         similitud
  from elegidos
  order by similitud desc, origen desc, nombre
$$;

-- Siembra con densidad en semillas/ha (RN-13): la unidad "semilla" se pasa a bolsas con las semillas por bolsa.
alter table public.labor_insumo drop constraint labor_insumo_unidad_check;
alter table public.labor_insumo
  add constraint labor_insumo_unidad_check check (unidad in ('l', 'kg', 'bolsa', 'unidad', 'semilla'));
alter table public.labor_insumo alter column cantidad type numeric(16, 3);
alter table public.labor_insumo alter column dosis_ha type numeric(16, 4);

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
  if new.cantidad_producto <= 0 then
    raise exception 'la cantidad es demasiado chica' using errcode = '23514';
  end if;
  -- Precio del momento (RN-10): el promedio vigente, el mismo que guarda el movimiento de stock.
  new.precio_unitario_usd := p.precio_promedio_usd;
  new.costo_usd := round(new.cantidad_producto * p.precio_promedio_usd, 2);
  return new;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function app.nombre_visible(text, numeric), app.buscar_productos(text, text, int),
  app.producto_desde_catalogo(uuid, numeric) to micampo_app;
