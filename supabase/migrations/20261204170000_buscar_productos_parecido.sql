-- Parecido mínimo en la búsqueda de productos (RB-26, RB-28, RF-03). Decisión del equipo del 4/12/2026.
-- Antes la búsqueda devolvía siempre hasta p_limite productos aunque no se parecieran en nada a lo buscado
-- ("qwxz" traía "Glifosato"), y el bot, que usa directo el único resultado (RB-26), podía elegir un producto
-- equivocado y mover stock y costos de otro. Ahora un candidato entra solo si:
--   * su similitud con el texto es de 0,3 o más, o
--   * el texto buscado (normalizado) es prefijo del nombre, del nombre visible o de algún alias, o de alguna
--     de sus palabras. Así el panel sigue sugiriendo mientras se escribe ("gl" -> Glifosato, RF-03), aunque con
--     2 o 3 letras la similitud de trigramas sea baja.
-- Firma, columnas, orden (similitud desc, propio antes que catálogo, nombre), límite y visibilidad del precio
-- (RB-18) no cambian.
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
           ) as similitud,
           (app.normalizar(p_texto) <> ''
            and (position(' ' || app.normalizar(p_texto) in ' ' || app.normalizar(c.nombre)) > 0
                 or position(' ' || app.normalizar(p_texto) in
                             ' ' || app.normalizar(app.nombre_visible(c.nombre, c.concentracion_pct))) > 0
                 or exists (select 1 from unnest(c.alias) a
                            where position(' ' || app.normalizar(p_texto) in ' ' || app.normalizar(a)) > 0))
           ) as es_prefijo
    from candidatos c
    where p_categoria is null or c.categoria = p_categoria
  ),
  elegidos as (
    select * from puntuados
    where similitud >= 0.3 or es_prefijo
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

grant execute on function app.buscar_productos(text, text, int) to micampo_app;
revoke execute on all functions in schema app from public;
