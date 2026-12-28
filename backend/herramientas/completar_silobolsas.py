"""Completar el uso de las vacías anteriores al descuento automático (RF-19, RN-09, RN-10).

Desde backend, con MICAMPO_REVISION_DSN de administración en el entorno:
    python -m herramientas.completar_silobolsas
    python -m herramientas.completar_silobolsas --aplicar UUID_DE_ARMADO [OTRO_UUID ...]

Sin argumentos solo lista. Revisar con el dueño antes de aplicar: una bolsa ajena o con uso ya cargado
puede no tener vínculo. No guardar el listado en el repo. Solo se procesan los IDs revisados y se vuelven
a comprobar las condiciones bajo bloqueo. El trigger de uso fija el precio actual (o lo deja pendiente)
y marca el stock negativo. Se conserva la fecha, autor, origen y mensaje del armado.
"""
import argparse
import os
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

# No filtrar por kilos restantes. Tampoco alcanza con buscar usos en la fecha del armado: se pudieron
# cargar días después o juntos en un solo movimiento. Ante cualquier uso manual vigente, revisar.
PENDIENTES = """
with productos as (
    select establecimiento_id, count(*) as clases, (array_agg(id))[1] as producto_id
    from public.producto where categoria = 'silobolsa' group by establecimiento_id
), manuales as (
    select m.establecimiento_id, array_agg(m.id order by m.fecha, m.id) as usos
    from public.movimiento_stock m join public.producto p on p.id = m.producto_id
    where p.categoria = 'silobolsa' and m.tipo = 'uso' and m.anulada_en is null and m.silobolsa_id is null
    group by m.establecimiento_id
)
select e.nombre as establecimiento, s.id, s.nombre, s.fecha, p.id as producto_id, p.nombre as producto,
       coalesce(st.stock, 0) as stock, round(p.precio_promedio_usd, 2) as gasto_usd, m.usos,
       case when c.clases is null then 'sin producto'
            when c.clases > 1 then 'varios productos'
            when not p.activo then 'producto inactivo'
            when m.usos is not null then 'posible uso manual'
       end as revisar
from public.silobolsa s join public.establecimiento e on e.id = s.establecimiento_id
left join productos c on c.establecimiento_id = e.id
left join public.producto p on c.clases = 1 and p.id = c.producto_id
left join public.stock_producto st on st.producto_id = p.id
left join manuales m on m.establecimiento_id = e.id
where s.anulada_en is null and not exists (
    select 1 from public.movimiento_stock v where v.establecimiento_id = e.id and v.silobolsa_id = s.id)
order by e.id, s.fecha, s.creado_en, s.id
"""


def pendientes(conn):
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(PENDIENTES).fetchall()


def completar(conn, elegidas: set[UUID]) -> list[UUID]:
    cargadas = []
    with conn.transaction():
        # Evitar que entren usos manuales, altas de producto o anulaciones entre la revisión y la escritura.
        conn.execute("lock table public.silobolsa, public.producto, public.movimiento_stock "
                     "in share row exclusive mode nowait")
        for fila in pendientes(conn):
            if fila["id"] not in elegidas or fila["revisar"]:
                continue
            conn.execute("""
                insert into public.movimiento_stock
                    (establecimiento_id, producto_id, fecha, cantidad, tipo, silobolsa_id, creado_por, origen, mensaje_id)
                select establecimiento_id, %s, fecha, -1, 'uso', id, creado_por, origen, mensaje_id
                from public.silobolsa where id = %s
                """, (fila["producto_id"], fila["id"]))
            cargadas.append(fila["id"])
    return cargadas


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--aplicar", type=UUID, nargs="+", metavar="UUID")
    args = parser.parse_args()
    with psycopg.connect(os.environ["MICAMPO_REVISION_DSN"], autocommit=True) as conn:
        if args.aplicar:
            elegidas = set(args.aplicar)
            cargadas = completar(conn, elegidas)
            print("Usos cargados:", *cargadas)
            print("Sin cambios:", *(elegidas - set(cargadas)))
        conn.read_only = True
        saldos = {}
        for fila in pendientes(conn):
            print(fila["establecimiento"], fila["fecha"], fila["nombre"], fila["id"])
            if fila["revisar"]:
                print("  Revisar:", fila["revisar"], "· Usos manuales:", *(fila["usos"] or []))
                continue
            producto = fila["producto_id"]
            saldos[producto] = saldos.get(producto, fila["stock"]) - 1
            gasto = fila["gasto_usd"]
            print(" ", fila["producto"], "· Stock con el descuento:", saldos[producto],
                  "· Gasto:", "pendiente" if gasto is None else f"US$ {gasto}")


if __name__ == "__main__":
    main()
