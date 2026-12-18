-- Alias del catálogo que elegían un producto sin preguntar (RB-26, RF-36). Decisión del equipo del 18/12/2026.
--
--   * "cleto", "flumi", "imazeta" y "fosfato" eran alias exactos de un producto y también el comienzo de otro
--     (Cletodim 24% y 36%, Flumioxazin 48% y 30%, Imazetapir líquido y sólido, Fosfato diamónico y monoamónico). El
--     bot tomaba el primero y podía mover el stock y el costo del equivocado. Sin el alias se siguen encontrando
--     los dos, por el comienzo del nombre, y el bot pregunta cuál.
--   * "Roundup" a secas es líquido: pasa a ser alias del Glifosato 66%. Antes iba al Glifosato 79%, en kilos, por el
--     comienzo de "Roundup Control Max", que sigue siendo del 79%.
--
-- Se corrigen el catálogo (igual que supabase/catalogo/catalogo_base.csv) y los productos que los establecimientos ya
-- copiaron de él. Los demás alias quedan como están, y lo ya cargado no cambia (RN-10). Se puede correr dos veces.
do $$
declare
  c record;
begin
  for c in
    select p.id, s.alias
    from (values (1006, 'flumi'), (1011, 'imazeta'), (1013, 'cleto'), (5002, 'fosfato')) as s (codigo, alias)
    join public.catalogo_producto p on p.codigo = s.codigo
  loop
    update public.catalogo_producto p
    set alias = array(select a from unnest(p.alias) with ordinality as t (a, n)
                      where app.normalizar(a) <> c.alias order by n)
    where p.id = c.id and exists (select 1 from unnest(p.alias) a where app.normalizar(a) = c.alias);
    update public.producto p
    set alias = array(select a from unnest(p.alias) with ordinality as t (a, n)
                      where app.normalizar(a) <> c.alias order by n)
    where p.catalogo_id = c.id and exists (select 1 from unnest(p.alias) a where app.normalizar(a) = c.alias);
  end loop;

  select id into c from public.catalogo_producto where codigo = 1001;
  if found then
    update public.catalogo_producto p set alias = 'Roundup'::text || p.alias
    where p.id = c.id and not exists (select 1 from unnest(p.alias) a where app.normalizar(a) = 'roundup');
    update public.producto p set alias = 'Roundup'::text || p.alias
    where p.catalogo_id = c.id and not exists (select 1 from unnest(p.alias) a where app.normalizar(a) = 'roundup');
  end if;
end
$$;
