"""Consulta de compras del bot: «pasame las compras de la última semana», «¿cuánto glifosato compré?», «¿a cuánto pagué
el cletodim la última vez?», «¿qué le compré a Pérez?» (RB-17, RB-18, HU-07; propuesta aprobada el 26/12/2026).

El modelo solo elige el período, el producto y el proveedor. Las compras salen de listar_compras, la misma operación
del panel (GET /api/compras).

- Un renglón por producto comprado, con su fecha: de la compra más nueva a la más vieja y, el mismo día, de mayor a
  menor importe. Hasta 10; el resto va sumado.
- Sin período, los últimos 30 días. Si se nombra un producto o un proveedor, el último año: «la última vez» puede haber
  sido hace meses.
- El producto se busca como en las cargas (nombre, marca o alias). Si hay varios parecidos («glifosato» de dos
  concentraciones), van todos, cada uno con su nombre.
- Lo comprado va al stock: no es el gasto de los lotes (operaciones/gastos.py), que cuenta lo que se aplicó.
- Con el IVA prendido, los renglones y el título van sin IVA y al final va una sola vez el de todo lo listado.
- El encargado sin costos ve productos y cantidades, sin precios ni un orden que los deje adivinar.
"""
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from micampo.bot.cargas.comun import fmt_numero, fmt_plata, lineas_iva
from micampo.bot.cargas.productos import los_que_coinciden
from micampo.bot.textos import normalizar
from micampo.operaciones.compras import listar_compras
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.iva import iva_de_compra, juntar, muestra_iva
from micampo.operaciones.productos import buscar_productos

MAX_LINEAS = 10
DIAS = 30
DIAS_NOMBRADO = 365
_UNIDADES = {"l": ("l", "l"), "kg": ("kg", "kg"), "bolsa": ("bolsa", "bolsas"), "unidad": ("unidad", "unidades"), "m": ("m", "m")}


def _texto(dicho) -> str | None:
    return " ".join(dicho.split()) if isinstance(dicho, str) and dicho.strip() else None


def _cantidad(cantidad: Decimal, unidad: str) -> str:
    uno, varias = _UNIDADES.get(unidad, (unidad, unidad))
    return f"{fmt_numero(cantidad, 3)} {uno if cantidad == 1 else varias}"


def _importe(item) -> Decimal | None:
    """Lo que costó ese producto en la compra, en dólares; None si no tiene precio."""
    if item.precio_unitario_usd is None:
        return None
    return (item.cantidad * item.precio_unitario_usd).quantize(Decimal("0.01"), ROUND_HALF_UP)


def _coincide(texto: str, nombre: str) -> bool:
    """Todas las palabras dichas están en el nombre, en singular o plural."""
    en = f" {normalizar(nombre)} "
    return all(f" {p}" in en or (len(p) > 3 and f" {p.removesuffix('s')}" in en) for p in normalizar(texto).split())


def _del_producto(conn: psycopg.Connection, dicho: str, filas: list) -> list | None:
    """Las filas del producto dicho; None si no es ninguno de los suyos. Se busca entre todo lo que se compra; si no
    aparece, por el nombre del renglón."""
    ids = {e.producto_id for e in los_que_coinciden(
        conn, dicho, [e for e in buscar_productos(conn, dicho, para="compra") if e.producto_id is not None])}
    encontradas = [f for f in filas if f[1].producto_id in ids or not ids and _coincide(dicho, f[1].producto)]
    return encontradas if ids or encontradas else None


def _linea(compra, item, anio: bool, costos: bool) -> str:
    """«- 21/12, Cletodim: 500 l a US$ 11,85, US$ 5.925»."""
    f = compra.fecha
    texto = f"- {f.day}/{f.month}{f'/{f.year}' if anio else ''}, {item.producto}: {_cantidad(item.cantidad, item.unidad)}"
    if not costos:
        return texto
    if item.precio_unitario_usd is None:
        return texto + ", sin precio"
    return texto + f" a {fmt_plata(item.precio_unitario_usd, 'USD')}, {fmt_plata(_importe(item), 'USD')}"


def responder(conn: psycopg.Connection, eleccion: dict, referencia: date, periodo=None) -> tuple[str, dict]:
    """`periodo`: ya resuelto (micampo.bot.consultas.Periodo), o None si no se dijo."""
    producto, proveedor = _texto(eleccion.get("producto")), _texto(eleccion.get("proveedor"))
    if periodo is not None:
        desde, hasta, nombre = periodo.desde, periodo.hasta, periodo.nombre
    elif producto or proveedor:
        desde, hasta, nombre = referencia - timedelta(days=DIAS_NOMBRADO - 1), referencia, "en el último año"
    else:
        desde, hasta, nombre = referencia - timedelta(days=DIAS - 1), referencia, f"los últimos {DIAS} días"
    detalle = {"consulta": "compras", "producto": producto, "proveedor": proveedor, "desde": desde.isoformat(),
               "hasta": hasta.isoformat()}
    costos = ve_costos(conn)
    compras = listar_compras(conn, desde, hasta)
    sin_proveedor = sum(1 for c in compras if c.proveedor is None)
    if proveedor:
        compras = [c for c in compras if c.proveedor and _coincide(proveedor, c.proveedor)]
    filas = [(c, i) for c in compras for i in c.items]
    if producto:
        filas = _del_producto(conn, producto, filas)
        if filas is None:
            return f"No encontré «{producto}» entre tus compras ni tus productos.", {**detalle, "resultado": "sin_producto"}
    anio = desde.year != hasta.year
    dia = (lambda d: f"{d.day}/{d.month}/{d.year}") if anio else (lambda d: f"{d.day}/{d.month}")
    rango = f"del {dia(desde)} al {dia(hasta)}" if desde != hasta else f"el {dia(desde)}"
    de_que = (f" de {producto}" if producto else "") + (f" a {proveedor}" if proveedor else "")
    if not filas:
        texto = f"No hay compras cargadas{de_que} {nombre} ({rango})."
        if proveedor and sin_proveedor:
            texto += (" Hay 1 compra sin el proveedor cargado." if sin_proveedor == 1 else
                      f" Hay {sin_proveedor} compras sin el proveedor cargado.")
        return texto, {**detalle, "resultado": "ninguna"}
    if costos:
        filas.sort(key=lambda f: (-f[0].fecha.toordinal(), -(_importe(f[1]) or 0), normalizar(f[1].producto)))
    else:
        filas.sort(key=lambda f: (-f[0].fecha.toordinal(), normalizar(f[1].producto)))
    total = sum((_importe(i) or Decimal(0) for _c, i in filas), Decimal(0))
    con_precio = any(i.precio_unitario_usd is not None for _c, i in filas)
    # «Compras de esta semana», «Compras de los últimos 30 días», «Compras de Cletodim, este mes», «… en octubre».
    cuando = f" {nombre}" if nombre.startswith("en ") else f", {nombre}" if de_que else f" de {nombre}"
    lineas = [f"Compras{de_que}{cuando} ({rango}):" + (f" {fmt_plata(total, 'USD')}" if costos and con_precio else "")]
    if producto and len(filas) > 1 and len({i.producto_id for _c, i in filas}) == 1:
        lineas.append(f"En total: {_cantidad(sum(i.cantidad for _c, i in filas), filas[0][1].unidad)}.")
    corte = MAX_LINEAS if len(filas) > MAX_LINEAS + 1 else len(filas)       # uno solo de más se muestra
    lineas += [_linea(c, i, anio, costos) for c, i in filas[:corte]]
    if filas[corte:]:
        resto = sum((_importe(i) or Decimal(0) for _c, i in filas[corte:]), Decimal(0))
        lineas.append(f"- Y {len(filas) - corte} más en el panel" + (f": {fmt_plata(resto, 'USD')}" if costos else ""))
    if con_precio and muestra_iva(conn):
        iva = juntar(iva_de_compra([i], c.tipo_cambio) for c, i in filas)
        if iva.lineas:
            lineas += lineas_iva(iva, total)
            detalle["iva_usd"] = str(iva.sumar("iva_usd"))
    sin_precio = sum(1 for _c, i in filas if i.precio_unitario_usd is None)
    if costos and sin_precio:
        lineas.append("Ojo: hay 1 producto sin precio; el total puede ser mayor." if sin_precio == 1 else
                      f"Ojo: hay {sin_precio} productos sin precio; el total puede ser mayor.")
    detalle["compra_ids"] = list(dict.fromkeys(str(c.id) for c, _i in filas))
    if costos:
        detalle["total_usd"] = str(total)
    return "\n".join(lineas), {**detalle, "resultado": "compras"}
