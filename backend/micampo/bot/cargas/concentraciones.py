"""Varios productos de una misma carga que solo cambian en la concentración: una sola pregunta para todos, que se
contesta con los porcentajes («69 y 24»). Decisión del 24/12/2026, que cambia RB-26 cuando hay dos o más para elegir:

    ¿Cuál es cada uno? Por ejemplo: «69 y 24»

    Glifosato: 69%, 66% o 79%
    Cletodim: 24%, 48% o 36%

Los demás se siguen preguntando de a uno, con la lista numerada de productos.py: las semillas, los que tienen una opción
sin porcentaje y los que ofrecen "Ninguno, crearlo nuevo" (RB-28).
"""
import re
import unicodedata
from typing import NamedTuple

from micampo.bot.cargas import productos as prod_bot
from micampo.bot.cargas.comun import _RELLENO
from micampo.bot.textos import normalizar

_CON_PORCENTAJE = re.compile(r"(.*\S) (\d+(?:,\d+)?)%")
_NUMERO = r"\d+(?:[.,]\d+)?"
_SOBRAN = _RELLENO | {"para", "porciento", "bueno"}
_LETRAS_ABREVIATURA = 4                         # «glifo» es Glifosato y «cleto», Cletodim


class Producto(NamedTuple):
    nombre: str
    opciones: dict[str, dict]                   # "10,6" -> la opción del borrador, en el orden de la lista


def _producto(item: dict) -> Producto | None:
    """El producto con sus porcentajes, si es lo único que distingue sus opciones."""
    opciones = item.get("opciones") or []
    partes = [_CON_PORCENTAJE.fullmatch(o["nombre"]) for o in opciones]
    if item.get("ofrecer_nuevo") or not opciones or not all(partes) or len({normalizar(m[1]) for m in partes}) > 1:
        return None
    por_numero = {m[2]: o for m, o in zip(partes, opciones)}
    return Producto(partes[0][1], por_numero) if len(por_numero) == len(opciones) else None


def juntos(items: list[dict], n: int) -> dict[int, Producto]:
    """Los productos que se preguntan junto con el `n`, por su posición en la carga. Vacío si se pregunta solo."""
    grupo = {k: p for k, p in ((k, _producto(i)) for k, i in enumerate(items)) if p}
    distintos = {normalizar(p.nombre) for p in grupo.values()}
    return grupo if n in grupo and len(grupo) > 1 and len(distintos) == len(grupo) else {}


def buscar_los_que_siguen(conn, items: list[dict], n: int, nuevo) -> None:
    """Hay que preguntar por el producto `n`: si se puede juntar con otros, busca ya los que le siguen."""
    if _producto(items[n]):
        for item in items[n + 1:]:
            prod_bot.resolver(conn, item, nuevo)


def _enumerar(textos: list[str], ultimo: str) -> str:
    return f" {ultimo} ".join([", ".join(textos[:-1]), textos[-1]])


def pregunta(grupo: dict[int, Producto]) -> str:
    ejemplo = _enumerar([next(iter(p.opciones)) for p in grupo.values()], "y")
    return f"¿Cuál es cada uno? Por ejemplo: «{ejemplo}»\n\n" + "\n".join(
        f"{p.nombre}: {_enumerar([f'{numero}%' for numero in p.opciones], 'o')}" for p in grupo.values())


def responder(items: list[dict], grupo: dict[int, Producto], texto: str) -> bool:
    """Elige los productos que dice la respuesta; alcanza con uno. Devuelve False, sin tocar nada, si dice algo más o si
    no es seguro cuál es cuál: la lee el modelo."""
    dicho = _leer(items, grupo, texto)
    if not dicho:
        return False
    # «glifosato 69» o «69 de glifosato»: si las dos lecturas valen y no dicen lo mismo, no se adivina.
    lecturas = [x for x in (_repartir(grupo, dicho), _repartir(grupo, dicho[::-1], al_reves=True)) if x]
    if not lecturas or lecturas[0] != lecturas[-1]:
        return False
    for n, numero in lecturas[0].items():
        prod_bot.elegir_producto(items[n], grupo[n].opciones[numero])
    return True


def _leer(items: list[dict], grupo: dict[int, Producto], texto: str) -> list[int | str] | None:
    """Los productos (su posición) y los porcentajes (texto) de la respuesta, en el orden en que se dijeron. None si hay
    otra cosa: un dato más («y agregale aceite») no se puede perder."""
    plano = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    nombres = {normalizar(nombre): n for n, p in grupo.items() for nombre in (p.nombre, items[n]["producto_dicho"])}
    conocidos = {numero for p in grupo.values() for numero in p.opciones}
    # Los nombres van primero («2,4-D» no son dos números), y el más largo antes que el que es una parte suya.
    en_orden = sorted(nombres, key=len, reverse=True)
    patron = "|".join([rf"(?P<n{k}>\b{r'\W*'.join(map(re.escape, nombre.split()))}\b)" for k, nombre in enumerate(en_orden)]
                      + [rf"(?P<numero>{_NUMERO})", r"(?P<palabra>\w+)"])
    dicho: list[int | str] = []
    for m in re.finditer(patron, plano):
        if m.lastgroup == "numero":
            numero = m[0].replace(".", ",")
            partes = [numero] if numero in conocidos else numero.split(",")         # «69,24» son dos
            if not set(partes) <= conocidos:
                return None
            dicho += partes
        elif m.lastgroup == "palabra":
            abreviados = {n for nombre, n in nombres.items()
                          if len(m[0]) >= _LETRAS_ABREVIATURA and nombre.startswith(m[0])}
            if len(abreviados) == 1:
                dicho += abreviados
            elif m[0] not in _SOBRAN:
                return None
        else:
            dicho.append(nombres[en_orden[int(m.lastgroup[1:])]])
    return dicho


def _repartir(grupo: dict[int, Producto], dicho: list[int | str], al_reves: bool = False) -> dict[int, str] | None:
    """El porcentaje de cada producto, si cada nombre va justo antes de su número. Los números sin nombre van en el orden
    de la pregunta o, si así no existen, a los únicos productos que los tienen."""
    elegidos: dict[int, str] = {}
    sueltos: list[str] = []
    nombrado = None
    for x in dicho:
        if isinstance(x, int):
            if nombrado is not None or x in elegidos:
                return None
            nombrado = x
        elif nombrado is None:
            sueltos.append(x)
        elif x not in grupo[nombrado].opciones:
            return None
        else:
            elegidos[nombrado], nombrado = x, None
    if nombrado is not None:
        return None
    quedan = [n for n in grupo if n not in elegidos]
    if al_reves:
        sueltos.reverse()
    if len(sueltos) == len(quedan) and all(x in grupo[n].opciones for x, n in zip(sueltos, quedan)):
        return elegidos | dict(zip(quedan, sueltos))
    posibles = _posibles(grupo, sueltos, quedan)
    return elegidos | posibles[0] if posibles and all(p == posibles[0] for p in posibles) else None


def _posibles(grupo: dict[int, Producto], numeros: list[str], quedan: list[int]) -> list[dict[int, str]]:
    """Todas las formas de darle un producto distinto a cada número."""
    if not numeros:
        return [{}]
    return [{n: numeros[0], **resto} for n in quedan if numeros[0] in grupo[n].opciones
            for resto in _posibles(grupo, numeros[1:], [q for q in quedan if q != n])]
