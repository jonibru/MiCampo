-- Claves contra duplicados del panel (decisión del equipo, 3/12/2026; RNF-01, como RB-02 para WhatsApp).
--
-- El panel manda una clave única (encabezado Idempotency-Key) con cada carga. Si se corta la señal justo después de
-- guardar, el panel puede reintentar con la misma clave: el backend la encuentra acá y devuelve la misma respuesta,
-- sin volver a cargar. La clave se anota en la misma transacción que la carga: quedan las dos o ninguna.
--
-- No es un registro para mirar después (para eso está la auditoría): se consulta antes de cargar. Vale 72 horas;
-- pasado ese plazo la misma clave cuenta como nueva, y app.limpiar_claves_idempotencia borra las vencidas.

create table public.clave_idempotencia (
  id uuid primary key default gen_random_uuid(),
  establecimiento_id uuid not null references public.establecimiento (id),
  usuario_id uuid not null default app.usuario_id() references public.usuario (id),
  -- Lo que genere el panel (por ejemplo un UUID): caracteres ASCII visibles, sin espacios.
  clave text not null check (clave ~ '^[!-~]{1,200}$'),
  -- Qué pedido fue (método y ruta) y la huella de su cuerpo: la misma clave con otros datos no es un reintento.
  operacion text not null check (operacion ~ '^(POST|PUT|PATCH|DELETE) /api/[!-~]{1,250}$'),
  huella text not null check (huella ~ '^[0-9a-f]{64}$'),
  estado_http integer not null check (estado_http between 200 and 299),
  respuesta jsonb,
  creado_en timestamptz not null default now(),
  unique (establecimiento_id, usuario_id, clave)
);
create index clave_idempotencia_creado_idx on public.clave_idempotencia (creado_en);

select app.proteger_tabla('public.clave_idempotencia');
select app.rechazar_no_finitos('public.clave_idempotencia');

-- Cada usuario ve y usa solo sus claves: una respuesta guardada puede traer importes (una compra del dueño) que un
-- encargado no debe ver (RB-18). Se suma a las políticas de app.proteger_tabla.
create policy clave_idempotencia_propia on public.clave_idempotencia as restrictive for all to micampo_app
  using (usuario_id = app.usuario_id())
  with check (usuario_id = app.usuario_id());

-- El backend solo anota claves nuevas y, al vencer una, la vuelve a usar (no cambia de dueño ni de establecimiento).
revoke update on public.clave_idempotencia from micampo_app;
grant update (operacion, huella, estado_http, respuesta, creado_en) on public.clave_idempotencia to micampo_app;

-- Borra las claves de más de 72 horas. La llama el servicio cada tanto; el backend no puede borrar filas.
create function app.limpiar_claves_idempotencia() returns integer
language plpgsql security definer set search_path = ''
as $$
declare
  v_borradas integer;
begin
  delete from public.clave_idempotencia where creado_en < now() - interval '72 hours';
  get diagnostics v_borradas = row_count;
  return v_borradas;
end
$$;

revoke execute on all functions in schema app from public;
grant execute on function app.limpiar_claves_idempotencia() to micampo_app;
