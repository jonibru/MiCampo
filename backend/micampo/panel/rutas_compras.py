"""Endpoints de compras de insumos para el panel (contrato: docs/api-panel.md; RF-04, RF-05, RN-01, RN-04, RN-09,
RN-16, RB-18, RB-19, RB-28, RB-29).

Usa las mismas operaciones y validaciones que el bot (micampo.operaciones.compras). Un producto del catálogo se agrega
al cargar (RB-19) y uno nuevo se crea en la misma transacción que la compra, sin precio (RB-28); si ya había un
repuesto, silobolsa u otro igual, la compra se suma a ese. El encargado sin
costos carga y ve las compras sin ningún importe (RB-18); lo que dice de precio queda guardado igual (es su dato).
"""
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

import psycopg
from fastapi import APIRouter, Request

from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones import compras as op
from micampo.operaciones.comun import sin_importes, ve_costos
from micampo.operaciones.iva import juntar, muestra_iva
from micampo.operaciones.productos import crear_producto, nombre_si_ya_estaba
from micampo.panel.datos import fecha as _fecha, fecha_requerida, iva_json, numero_texto, objeto, referencia, texto_o_nada, uuid_de

DIAS_POR_DEFECTO = 30


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date]) -> None:

    @rutas.get("/compras")
    def listar(request: Request, desde: str | None = None, hasta: str | None = None):
        with sesion(request) as (conn, _s):
            h = _fecha(hasta, "hasta") if hasta else hoy()
            d = _fecha(desde, "desde") if desde else max(h, date(1, 1, 31)) - timedelta(days=DIAS_POR_DEFECTO)
            if d > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            lista = op.listar_compras(conn, d, h)
            r = {"desde": d.isoformat(), "hasta": h.isoformat(),
                 "total_usd": str(sum((c.total_usd for c in lista), start=Decimal("0.00"))),
                 "compras": [_compra(c) for c in lista]}
            if muestra_iva(conn):
                r["iva"] = iva_json(juntar(c.iva for c in lista),
                                    usd=sum((c.total_usd for c in lista), start=Decimal("0.00")))
            return r if ve_costos(conn) else sin_importes(r)

    @rutas.post("/compras/revisar")
    async def revisar(request: Request):
        def operacion(conn, cuerpo):
            cuerpo = objeto(cuerpo)
            resultado = []
            with conn.transaction() as punto:        # los productos nuevos y la compra se prueban y se deshacen
                datos = _datos(conn, cuerpo, hoy())
                compra, avisos = _como_dato(op.revisar_compra, conn, datos)
                costos = ve_costos(conn)
                resultado.append({
                    **_compra(compra, revision=True, altas=_altas(conn, cuerpo, compra)),
                    "avisos": [{"producto": a.producto,
                                "texto": a.texto if costos else
                                f"El precio de {a.producto} se aleja mucho de lo habitual."} for a in avisos]})
                raise psycopg.Rollback(punto)
            r = resultado[0]
            return r if ve_costos(conn) else sin_importes(r)
        return await con_cuerpo(request, operacion)

    @rutas.post("/compras", status_code=201)
    async def guardar(request: Request):
        def operacion(conn, cuerpo):
            datos = _datos(conn, objeto(cuerpo), hoy())
            r = _compra(op.obtener_compra(conn, _como_dato(op.cargar_compra, conn, datos)))
            return r if ve_costos(conn) else sin_importes(r)
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/compras/{compra_id}/anular", status_code=204)
    async def anular(request: Request, compra_id: str):
        def operacion(conn, cuerpo):
            motivo = objeto(cuerpo, opcional=True).get("motivo")
            if motivo is not None and not isinstance(motivo, str):
                raise ErrorValidacion("El motivo tiene que ser un texto.", "motivo")
            op.anular_compra(conn, uuid_de(compra_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)


def _como_dato(f, *args):
    """Lo que "no existe" al cargar es un dato del cuerpo (el producto de un renglón): 422, no 404."""
    try:
        return f(*args)
    except NoExiste as e:
        raise ErrorValidacion(str(e), e.campo) from None


def _texto(valor) -> str | None:
    return None if valor is None else str(valor)


def _items(cuerpo: dict) -> list:
    items = cuerpo.get("items")
    if items is None:
        raise ErrorValidacion("Falta al menos un producto.", "items")
    if not isinstance(items, list):
        raise ErrorValidacion("Los productos tienen que ir en una lista.", "items")
    return items


def _altas(conn, cuerpo: dict, compra: op.CompraCargada) -> list[str | None]:
    """Cómo entra cada producto al establecimiento: "catalogo" (RB-19), "nuevo" (RB-28), "existente" si lo que se cargó
    como nuevo ya estaba y se suma a ese, o None si se eligió uno de los propios."""
    altas = []
    for i, cargado in zip(_items(cuerpo), compra.items, strict=True):
        if i.get("nuevo") is not None:
            altas.append("existente" if nombre_si_ya_estaba(conn, cargado.producto_id) else "nuevo")
        else:
            altas.append("catalogo" if i.get("catalogo_id") else None)
    return altas


def _nuevo(conn, n: int, valor) -> UUID:
    """RB-28: crea el producto nuevo, sin precio (queda pendiente para el dueño), en la transacción en curso."""
    campo = f"items.{n}.nuevo"
    d = objeto(valor)
    try:
        return crear_producto(
            conn, nombre=texto_o_nada(d.get("nombre"), f"{campo}.nombre", "el nombre"),
            categoria=d.get("categoria"), unidad=d.get("unidad"),
            cultivo_id=referencia(d.get("cultivo_id"), f"{campo}.cultivo_id", "El cultivo no existe."),
            variedad=texto_o_nada(d.get("variedad"), f"{campo}.variedad", "la variedad"),
            kg_por_bolsa=numero_texto(d.get("kg_por_bolsa"), f"{campo}.kg_por_bolsa", "el peso por bolsa"),
            semillas_por_bolsa=numero_texto(d.get("semillas_por_bolsa"), f"{campo}.semillas_por_bolsa",
                                            "las semillas por bolsa"),
            concentracion_pct=numero_texto(d.get("concentracion_pct"), f"{campo}.concentracion_pct",
                                           "la concentración"),
            tipo_repuesto=d.get("tipo_repuesto"), modelo=texto_o_nada(d.get("modelo"), f"{campo}.modelo", "el modelo"),
            rodado=texto_o_nada(d.get("rodado"), f"{campo}.rodado", "el rodado"), sumar_si_existe=True)
    except NoExiste as e:
        raise ErrorValidacion(str(e), f"{campo}.cultivo_id") from None
    except ErrorValidacion as e:
        raise ErrorValidacion(str(e), f"{campo}.{e.campo}" if e.campo else campo) from None


def _datos(conn, cuerpo: dict, hoy: date) -> op.DatosCompra:
    if cuerpo.get("tipo_cambio") is not None:        # RN-16: va el actual
        raise ErrorValidacion("El tipo de cambio no se carga: se usa el actual.", "tipo_cambio")
    items = []
    for n, i in enumerate(_items(cuerpo)):
        if not isinstance(i, dict):
            raise ErrorValidacion("El producto no es válido.", f"items.{n}")
        producto = referencia(i.get("producto_id"), f"items.{n}.producto_id", "El producto no existe.")
        catalogo = referencia(i.get("catalogo_id"), f"items.{n}.catalogo_id", "El producto no está en el catálogo.")
        if i.get("nuevo") is not None:
            if producto is not None or catalogo is not None:
                raise ErrorValidacion("Va un producto, uno del catálogo o uno nuevo; no más de uno.",
                                      f"items.{n}.producto")
            producto = _nuevo(conn, n, i["nuevo"])
        items.append(op.preparar_item(n, producto, catalogo, numero_texto(i.get("cantidad"), f"items.{n}.cantidad",
                                                                             "la cantidad"),
                                      numero_texto(i.get("precio_unitario"), f"items.{n}.precio_unitario",
                                                   "el precio")))
    return op.preparar_compra(hoy=hoy, fecha=fecha_requerida(cuerpo), moneda=cuerpo.get("moneda"), items=items,
                              proveedor=texto_o_nada(cuerpo.get("proveedor"), "proveedor", "el proveedor"),
                              con_iva=cuerpo.get("precios_con_iva"))


def _item(i: op.ItemCargado, revision: bool, alta: str | None, con_iva: bool) -> dict:
    producto = {"id": str(i.producto_id), "nombre": i.producto, "unidad": i.unidad}
    if i.modelo is not None:                     # los repuestos, para distinguir homónimos
        producto["modelo"], producto["rodado"] = i.modelo, i.rodado
    r = {"producto": producto,
         "cantidad": str(i.cantidad), "precio_unitario": _texto(i.precio_unitario),
         "precio_unitario_usd": _texto(i.precio_unitario_usd), "precio_de_referencia": i.precio_de_referencia,
         "stock": str(i.stock), "precio_promedio_usd": _texto(i.precio_promedio_usd)}
    if con_iva:
        r["precio_con_iva"] = _texto(i.precio_con_iva)
    if revision:
        r["referencia_anterior_usd"] = _texto(i.referencia_anterior_usd)
        r["alta"] = alta
    return r


def _compra(c: op.CompraCargada, revision: bool = False, altas: list[str | None] | None = None) -> dict:
    altas = altas or [None] * len(c.items)
    r = {
        "fecha": c.fecha.isoformat(), "moneda": c.moneda, "proveedor": c.proveedor,
        "tipo_cambio": _texto(c.tipo_cambio), "monto_ars": _texto(c.monto_ars), "total_usd": str(c.total_usd),
        "original": None if c.original is None else {
            "monto_ars": str(c.original.monto_ars), "tipo_cambio": str(c.original.tipo_cambio), "fuente": c.original.fuente},
        "items": [_item(i, revision, a, c.iva is not None) for i, a in zip(c.items, altas, strict=True)],
    }
    if c.iva is not None:
        r["iva"] = iva_json(c.iva, usd=c.total_usd, ars=c.monto_ars)
    if revision:
        return r
    return {"id": str(c.id), **r, "origen": c.origen,
            "creado_por": {"id": str(c.creado_por), "nombre": c.creado_por_nombre},
            "creado_en": c.creado_en.astimezone(ZONA).isoformat(timespec="seconds"),
            "puede_anular": c.puede_anular}
