"""Quién cargó cada cosa (RF-38): «¿quién cargó la pulverización de hoy del lote frente?».

Pedido del 15/12/2026: el bot responde quién cargó una carga, cuándo y desde dónde (WhatsApp o panel). Como en el
panel, solo lo ve el dueño (RF-38); el encargado recibe SinPermiso. Se arma con las mismas operaciones que listan
cada carga en el panel (labores, lluvias, gasoil, desmontes, compras, silobolsas, granos y usos), sin anuladas y sin importes.
"""
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

import psycopg

from micampo.operaciones import SinPermiso
from micampo.operaciones.combustible import listar_combustible
from micampo.operaciones.desmontes import listar_desmontes
from micampo.operaciones.granos import listar_movimientos, que_fue
from micampo.operaciones.historial import SOLO_DUENO, TIPOS, tipos_de_labor
from micampo.operaciones.labores import listar_labores
from micampo.operaciones.lluvias import listar_lluvias
from micampo.operaciones.silobolsas import con_rotulo, silobolsas_armadas
from micampo.operaciones.usos import cuanto, listar_usos


@dataclass(frozen=True)
class Autoria:
    tipo: str                    # uno de TIPOS
    id: UUID
    fecha: date                  # la de la carga (lo que pasó), no la de cuando se cargó
    que: str                     # «Pulverización con mosquito, 77 ha», «Lluvia de 12 mm», «Compra de Glifosato»
    lote_id: UUID | None
    lote: str | None
    campo: str | None
    quien: str | None            # None si esa persona ya no es visible (RLS)
    origen: str                  # bot, panel o administrador
    creado_en: datetime


_GASOIL = {"compra": "Compra de gasoil", "entrega": "Gasoil que trajeron", "compra_entregada": "Compra de gasoil"}


def quien_cargo(conn: psycopg.Connection, desde: date, hasta: date, *, tipo: str | None = None,
                lote_ids: list[UUID] | None = None, tipo_labor: str | None = None,
                producto: str | None = None) -> list[Autoria]:
    """Las cargas vigentes entre dos fechas que coinciden, de la más nueva a la más vieja, con quién las cargó.
    `lote_ids` filtra labores, desmontes, silobolsas y cosechas (las lluvias, el gasoil y las compras son del establecimiento
    y no entran si se pide un lote). `producto` filtra compras y labores por el nombre de un producto usado."""
    if not conn.execute("select app.es_dueno()").fetchone()[0]:
        raise SinPermiso(SOLO_DUENO)
    codigos = tipos_de_labor(conn, tipo_labor) if tipo_labor else None
    tipos = {tipo} if tipo in TIPOS else ({"labor"} if codigos else set(TIPOS))
    lotes = set(lote_ids) if lote_ids is not None else None
    buscado = (producto or "").strip().lower()
    salida: list[Autoria] = []
    if "labor" in tipos:
        for l in listar_labores(conn, desde, hasta):
            if lotes is not None and l.lote_id not in lotes or codigos is not None and l.tipo_labor not in codigos:
                continue
            if buscado and not any(buscado in i.producto.lower() for i in l.insumos):
                continue
            que = l.tipo_labor_nombre + (f" ({l.descripcion})" if l.descripcion else "")
            salida.append(Autoria("labor", l.id, l.fecha, que, l.lote_id, l.lote, l.campo, l.creado_por_nombre,
                                  l.origen, l.creado_en))
    if "desmonte" in tipos and not buscado:
        for d in listar_desmontes(conn, desde, hasta):
            if lotes is None or d.lote_id in lotes:
                salida.append(Autoria("desmonte", d.id, d.fecha, "Desmonte", d.lote_id, d.lote_nombre,
                                      d.campo_nombre, d.creado_por_nombre, d.origen, d.creado_en))
    if "silobolsa" in tipos and not buscado:
        salida += [Autoria("silobolsa", s.id, s.fecha, f"{con_rotulo(s.nombre)} ({(s.kg / 1000).normalize():f} t de {s.cultivo.lower()})",
                           s.lote_id, s.lote, s.campo, s.creado_por_nombre, s.origen, s.creado_en)
                   for s in silobolsas_armadas(conn)
                   if desde <= s.fecha <= hasta and (lotes is None or s.lote_id in lotes)]
    if "grano" in tipos and not buscado:
        salida += [Autoria("grano", m.id, m.fecha, que_fue(m), m.lote_id, m.lote, m.campo if m.lote_id else None,
                           m.creado_por_nombre, m.origen, m.creado_en)
                   for m in listar_movimientos(conn, desde=desde, hasta=hasta) if lotes is None or m.lote_id in lotes]
    if "uso" in tipos and lotes is None:
        salida += [Autoria("uso", u.id, u.fecha, f"Uso de {cuanto(u.cantidad, u.unidad)} de {u.producto}", None, None,
                           None, u.creado_por_nombre, u.origen, u.creado_en)
                   for u in listar_usos(conn, desde, hasta) if not buscado or buscado in u.producto.lower()]
    if lotes is None and not buscado:
        if "lluvia" in tipos:
            salida += [Autoria("lluvia", x.id, x.fecha, f"Lluvia de {x.mm.normalize():f} mm" + (f" en {x.punto}" if x.punto else ""), None, None, None,
                               x.creado_por_nombre, x.origen, x.creado_en) for x in listar_lluvias(conn, desde, hasta)]
        if "gasoil" in tipos:
            salida += [Autoria("gasoil", x.id, x.fecha, f"{_GASOIL[x.tipo]}, {x.litros.normalize():f} litros", None, None,
                               None, x.creado_por_nombre, x.origen, x.creado_en)
                       for x in listar_combustible(conn, desde, hasta)]
    if "compra" in tipos and lotes is None:
        salida += _compras(conn, desde, hasta, buscado)
    return sorted(salida, key=lambda a: (a.fecha, a.creado_en), reverse=True)


def _compras(conn: psycopg.Connection, desde: date, hasta: date, buscado: str) -> list[Autoria]:
    filas = conn.execute(
        """select c.id, c.fecha,
                  string_agg(app.nombre_visible(p.nombre, p.concentracion_pct), ', ' order by m.orden),
                  case when c.origen = 'administrador' then 'Administrador' else u.nombre end, c.origen, c.creado_en
             from compra c
             join compra_item i on i.compra_id = c.id
             join producto p on p.id = i.producto_id
             join movimiento_stock m on m.compra_item_id = i.id
             left join usuario u on u.id = c.creado_por
            where c.establecimiento_id = app.establecimiento_id() and c.anulada_en is null
              and c.fecha between %s and %s
            group by c.id, u.nombre""", (desde, hasta)).fetchall()
    return [Autoria("compra", i, f, f"Compra de {productos}", None, None, None, quien, origen, creado)
            for i, f, productos, quien, origen, creado in filas if not buscado or buscado in productos.lower()]
