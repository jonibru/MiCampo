-- Gasoil comprado y gasoil traído (pedido del 23/12/2026; RF-45). «Compré 5000 litros» y «trajeron 5000 litros» son dos
-- cosas distintas: se compra una cantidad y la van trayendo (o se la va a buscar) de a poco. Cada carga dice cuál es:
--   * compra: se compró y todavía no lo trajeron. Suma a favor.
--   * entrega: lo trajeron, llegó o se retiró. Resta de lo que había a favor.
--   * compra_entregada: se compró y lo trajeron en el momento. No mueve el saldo.
-- El saldo a favor es lo comprado menos lo traído: la suma de las cargas vigentes, no una columna. Es lo que falta que
-- traigan, no lo que hay en el tanque: el stock de combustible sigue afuera. Puede quedar negativo si falta cargar una
-- compra: se permite y se avisa, como con el stock (RN-32).
-- Sigue sin sumar a ningún costo: el precio de cada labor ya incluye el gasoil (RN-11, RN-15).

alter table public.combustible
  add column tipo text not null default 'compra_entregada'
    constraint combustible_tipo check (tipo in ('compra', 'entrega', 'compra_entregada')),
  add column proveedor text
    constraint combustible_proveedor_visible check (proveedor is null or proveedor ~ '[^[:space:]   -‍    ⁠　﻿]');

comment on table public.combustible is
  'Gasoil comprado y gasoil traído: el saldo a favor es la resta. No es costo ni stock del tanque (RF-45, 23/12/2026).';
comment on column public.combustible.tipo is
  'compra suma al saldo a favor, entrega resta y compra_entregada no lo mueve. Lo cargado antes del 23/12/2026 quedó '
  'como compra_entregada (el valor por defecto), salvo las dos cargas de La Victoria de esta migración.';
comment on column public.combustible.proveedor is
  'A quién se le compró o quién lo trajo, si se dijo. Una nota: el saldo es uno solo, no por proveedor.';

grant insert (tipo, proveedor) on public.combustible to micampo_app;

-- La Victoria (pedido expreso del dueño, 23/12/2026): la carga de 60.000 litros es una compra y la de 15.000 es lo que
-- trajeron. Queda en la auditoría como cualquier cambio. Si no hay exactamente una de cada una, no se adivina.
do $$
declare
  v_est uuid;
  c record;
  v_cantidad int;
begin
  for v_est in select id from public.establecimiento where app.normalizar(nombre) in ('la victoria', 'establecimiento la victoria') loop
    for c in select * from (values (60000, 'compra'), (15000, 'entrega')) as x (litros, tipo) loop
      update public.combustible set tipo = c.tipo
      where establecimiento_id = v_est and litros = c.litros and anulada_en is null;
      get diagnostics v_cantidad = row_count;
      if v_cantidad <> 1 then
        raise exception 'La Victoria: se esperaba una carga de gasoil de % litros y hay %', c.litros, v_cantidad;
      end if;
    end loop;
  end loop;
end
$$;
