-- Audios del bot en Supabase Storage, sin la clave secreta en el servidor (RB-03, RNF-16, RNF-17).
--
-- La clave secreta de Supabase saltea todas las reglas de acceso (RLS): con ella, el servidor podría leer y
-- cambiar los datos y los audios de todos los establecimientos. En su lugar, el bot entra a Storage como un
-- usuario técnico de Supabase Auth que solo puede subir y leer audios en la carpeta 'audios-whatsapp'.
--
-- Ese usuario se marca con app_metadata.micampo = 'bot_audios'. app_metadata solo lo cambia un administrador
-- del proyecto (no el usuario mismo), así que nadie puede darse este permiso desde afuera. El usuario técnico no
-- tiene usuario de Mi Campo: el panel lo rechaza, y anon/authenticated no tienen permisos sobre las tablas.
--
-- Nada se borra ni se reemplaza: no hay reglas de UPDATE ni de DELETE (RN-09). Un audio se guarda una vez.

-- La carpeta: privada, solo audio, hasta 25 MB. En la nube ya existe (se creó a mano); esto la deja igual en
-- todos los entornos.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('audios-whatsapp', 'audios-whatsapp', false, 26214400, array['audio/*'])
on conflict (id) do update set
  public = false,
  file_size_limit = excluded.file_size_limit,
  allowed_mime_types = excluded.allowed_mime_types;

create policy "bot_audios_sube" on storage.objects
  for insert to authenticated
  with check (
    bucket_id = 'audios-whatsapp'
    and (auth.jwt() -> 'app_metadata' ->> 'micampo') = 'bot_audios'
  );

-- Leer hace falta para los enlaces temporales con los que después se escucha el audio (RF-38).
create policy "bot_audios_lee" on storage.objects
  for select to authenticated
  using (
    bucket_id = 'audios-whatsapp'
    and (auth.jwt() -> 'app_metadata' ->> 'micampo') = 'bot_audios'
  );
