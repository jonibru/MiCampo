-- Piezas mínimas de Supabase para probar las migraciones en una base de datos de prueba vacía.
-- Solo lo usan los tests (conftest.py): en Supabase real estos objetos ya existen.
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then
    create role anon nologin noinherit;
  end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then
    create role authenticated nologin noinherit;
  end if;
end
$$;
create schema if not exists auth;
create table if not exists auth.users (id uuid primary key, email text unique, raw_app_meta_data jsonb);
create schema if not exists extensions;

-- Storage: lo mínimo para las reglas de la carpeta de audios. auth.jwt() lee los claims como en Supabase.
create schema if not exists storage;
create table if not exists storage.buckets (
  id text primary key,
  name text not null,
  public boolean default false,
  file_size_limit bigint,
  allowed_mime_types text[]
);
create table if not exists storage.objects (
  id uuid primary key default gen_random_uuid(),
  bucket_id text references storage.buckets (id),
  name text
);
alter table storage.objects enable row level security;
grant usage on schema storage to anon, authenticated;
grant select, insert, update, delete on storage.objects to anon, authenticated;
grant usage on schema auth to anon, authenticated;
create or replace function auth.jwt() returns jsonb
language sql stable
as $$ select coalesce(nullif(current_setting('request.jwt.claims', true), ''), '{}')::jsonb $$;
grant execute on function auth.jwt() to anon, authenticated;
