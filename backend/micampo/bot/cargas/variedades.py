"""«60 y 62» es la variedad 60i62 (audios del 21/12/2026; RB-08, RB-26).

El transcriptor separa el nombre, y el modelo lo devuelve como un producto («soja 60 y 62») o como dos semillas («soja 60» y
«62»): la segunda terminaba creada como un producto nuevo. En una siembra y en una compra se unen, solo si hay una semilla con ese
nombre en el establecimiento o en el catálogo, y si la persona no le puso una cantidad o un precio distinto a cada una.
"""
import re
from decimal import Decimal

from micampo.bot.cargas import productos as prod_bot
from micampo.bot.cargas.comun import variedad_unida
from micampo.bot.textos import normalizar
from micampo.operaciones.productos import buscar_productos

_MITAD = re.compile(r"\b\d\d\b")
_VARIEDAD = re.compile(r"\d\di\d\d")


def unir_partidas(conn, insumos: list[dict]) -> None:
    """Une, en la misma lista, las semillas que son una sola variedad partida."""
    n = 0
    while n < len(insumos):
        for cuantas in (1, 2):
            unida = _unida(insumos[n:n + cuantas])
            if unida is not None and _existe(conn, unida):
                insumos[n:n + cuantas] = [unida]
                break
        n += 1


def _unida(partes: list[dict]) -> dict | None:
    """Esa semilla (o esas dos seguidas) como una variedad con su nombre entero. None si no puede ser una partida."""
    if any(p.get("producto_id") or p.get("catalogo_id") or p.get("nuevo") or p.get("opciones")
           or p.get("categoria") not in (None, "semilla") for p in partes):
        return None
    dichos = [p["producto_dicho"] for p in partes]
    if len(partes) == 1:
        dicho = variedad_unida(dichos[0])
        if dicho == dichos[0]:
            return None
    else:
        mitades = [_MITAD.findall(d) for d in dichos]
        if [len(m) for m in mitades] != [1, 1]:
            return None
        ya = normalizar(dichos[0]).split()
        resto = [p for p in _MITAD.sub(" ", dichos[1]).split() if normalizar(p) not in ya]      # «60» y «62 de soja»
        dicho = " ".join([_MITAD.sub(f"{mitades[0][0]}i{mitades[1][0]}", dichos[0]), *resto])
    cultivos = {normalizar(p["cultivo_dicho"]) for p in partes if p.get("cultivo_dicho")}
    con_precio = [p for p in partes if p.get("precio") is not None]
    if len(cultivos) > 1 or (len(con_precio) == 2 and not _mismo_precio(*con_precio)):
        return None
    con_cantidad = [p for p in partes if p.get("dosis_ha") is not None or p.get("cantidad") is not None]
    if len(con_cantidad) == 2 and not _misma_cantidad(*con_cantidad):
        return None
    base = (con_cantidad or partes)[0]
    unida = {**base, "producto_dicho": dicho}
    for clave in ("unidad", "categoria", "kg_por_bolsa", "cultivo_dicho", "precio", "precio_por", "precio_unidad",
                  "precio_original"):
        valor = next((p[clave] for p in (base, *partes) if p.get(clave) is not None), None)
        if valor is not None:                                 # el precio y el cultivo son de las compras
            unida[clave] = valor
    return unida


def _mismo_precio(a: dict, b: dict) -> bool:
    unidades = {p["precio_unidad"] for p in (a, b) if p.get("precio_unidad")}
    return Decimal(a["precio"]) == Decimal(b["precio"]) and a.get("precio_por") == b.get("precio_por") and len(unidades) < 2


def _misma_cantidad(a: dict, b: dict) -> bool:
    def igual(clave: str) -> bool:
        x, y = a.get(clave), b.get(clave)
        return x is y is None or (x is not None and y is not None and Decimal(x) == Decimal(y))
    return igual("dosis_ha") and igual("cantidad") and (a.get("unidad") or b.get("unidad")) == (b.get("unidad") or a.get("unidad"))


def _existe(conn, semilla: dict) -> bool:
    """Si hay una semilla que tiene todo lo dicho: «trigo 60i62» no es la soja, aunque sea el mismo número."""
    dicho = f"{semilla['producto_dicho']} {semilla.get('cultivo_dicho') or ''}"
    encontradas = buscar_productos(conn, _VARIEDAD.search(dicho).group(), "semilla")
    return any(prod_bot.lo_nombra(dicho, textos, e.cultivo) for e, textos in prod_bot.con_sus_alias(conn, encontradas))
