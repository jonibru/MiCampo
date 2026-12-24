"""El mismo producto dos veces en una labor (RB-08; audios del 21/12/2026).

La persona lo nombró dos veces, el modelo lo repitió, o son dos nombres de lo mismo («Roundup» y «glifosato 66»). La base suma
las dos cantidades, así que antes se pregunta: si es la misma, si va una sola o las dos; si son distintas, cuánto va. La
pregunta no lleva lista numerada: un «2» no puede ser a la vez la opción 2 y dos litros.
"""
import re
from decimal import Decimal

from micampo.bot.cargas import productos as prod_bot
from micampo.bot.textos import normalizar

_UNA = re.compile(r"\b(?:una sola|solo una|una vez|una nomas|(?:saca|borra|quita)(?:me|le)? una)\b")
_LAS_DOS = re.compile(r"\b(?:las dos|ambas|juntas|sumalas)\b")
_NO_LAS_DOS = re.compile(r"\bno (?:\w+ )?las dos\b|\blas dos no\b")
# Lo que acompaña a «una sola» o «las dos» sin cambiarlo.
_ALREDEDOR = {"si", "no", "eh", "bueno", "dale", "es", "va", "van", "son", "fue", "fueron", "era", "eran", "vez", "nomas"}


def par(insumos: list[dict]) -> tuple[int, int] | None:
    """Los números de dos insumos que son el mismo producto, salvo que la persona ya haya dicho que van los dos."""
    vistos = {}
    for n, insumo in enumerate(insumos):
        clave = normalizar(prod_bot.nombre_de(insumo))
        if clave in vistos and not insumo.get("van_los_dos"):
            return vistos[clave], n
        vistos.setdefault(clave, n)
    return None


def forma(insumos: list[dict]) -> str | None:
    """Si las dos cantidades son por ha ("dosis_ha") o en total ("cantidad"). None si es una de cada una."""
    a, b = (_medida(i)[0] for i in _los_dos(insumos))
    return a if a == b else None


def pregunta(insumos: list[dict]) -> str:
    a, b = _los_dos(insumos)
    nombre = prod_bot.nombre_de(a)
    if all(prod_bot.lo_nombra(i["producto_dicho"], [nombre]) for i in (a, b)):
        que = f"{nombre} quedó dos veces"
    else:
        que = f"«{a['producto_dicho']}» y «{b['producto_dicho']}» son lo mismo ({nombre})"
    suma = _sumados(a, b)
    if _iguales(a, b):
        return f"{que}, con {_cuanto(a)} cada una. ¿Va una sola o las dos ({_cuanto(suma)})?"
    que = f"{que}: {_cuanto(a)} y {_cuanto(b)}."
    if suma is None:
        return f"{que} ¿Cuánto va? Decime la dosis por ha o el total."
    return (f"{que} ¿Cuánto va {'por ha' if forma(insumos) == 'dosis_ha' else 'en total'}? "
            f"Si van las dos, son {_cuanto(suma)}.")


def responder(insumos: list[dict], texto: str, dicha: dict | None) -> list[dict] | None:
    """Los insumos que quedan con una respuesta corta, o None si hay que interpretarla. `dicha`: la cantidad, si el texto es
    solo eso."""
    iguales, t = _iguales(*_los_dos(insumos)), normalizar(texto)
    cuantas = 1 if t == "una" else 2 if t == "dos" and iguales else _cuantas(t)
    resto = set(_LAS_DOS.sub(" ", _UNA.sub(" ", t)).split()) - {"una", "dos"}
    if cuantas and resto <= _ALREDEDOR:
        return una_sola(insumos) if cuantas == 1 else _las_dos(insumos)
    if dicha is None or (iguales and t in ("1", "2")):        # con dos de 2 litros, «2» puede ser las dos o 2 litros
        return None
    return una_sola(insumos, dicha)


def con_lo_leido(insumos: list[dict], texto: str, cantidades: list[dict], sacar: list[str]) -> list[dict] | None:
    """Los insumos que quedan con lo que el modelo leyó en la respuesta: las cantidades que dijo para ese producto y los
    nombres que pidió sacar. None si no alcanza para saberlo."""
    a, b = _los_dos(insumos)
    cuantas = _cuantas(normalizar(texto))
    dichas = [_cuanto(_con(a, b, c)) for c in cantidades]
    if cuantas == 2 and set(dichas) <= {_cuanto(a), _cuanto(b)}:       # «las dos, la de 2 y la de 3»
        return _las_dos(insumos)
    if cantidades:                                                     # si las repite, no eligió ninguna
        return una_sola(insumos, cantidades[0]) if len(cantidades) == 1 else None
    nombradas = [i for i in (a, b) if normalizar(i["producto_dicho"]) in map(normalizar, sacar)]
    if len(nombradas) == 1:
        return [i for i in insumos if i is not nombradas[0]]
    return una_sola(insumos) if sacar or cuantas == 1 else None


def una_sola(insumos: list[dict], dicha: dict | None = None) -> list[dict]:
    """Sin el repetido, con la cantidad que dijo la persona. Si no dijo ninguna, con la que tenían las dos; si no era la
    misma no se elige: queda sin cantidad y se pregunta."""
    a, b = _los_dos(insumos)
    if dicha is not None:
        queda = _con(a, b, dicha)
    else:
        queda = a if _iguales(a, b) else {**a, "dosis_ha": None, "cantidad": None, "unidad": None}
    return [queda if i is a else i for i in insumos if i is not b]


def _las_dos(insumos: list[dict]) -> list[dict]:
    """Uno solo con la suma. Si no se pueden sumar (una dosis por ha y un total) quedan los dos, y no se pregunta más."""
    a, b = _los_dos(insumos)
    suma = _sumados(a, b)
    if suma is None:
        return [{**i, "van_los_dos": True} if i is b else i for i in insumos]
    return [suma if i is a else i for i in insumos if i is not b]


def _los_dos(insumos: list[dict]) -> tuple[dict, dict]:
    n, m = par(insumos)
    return insumos[n], insumos[m]


def _cuantas(t: str) -> int | None:
    """1 si dice que va una sola, 2 si van las dos. None si no lo dice, o si dice las dos cosas."""
    una, dos = bool(_UNA.search(t)), bool(_LAS_DOS.search(t)) and not _NO_LAS_DOS.search(t)
    return None if una == dos else 1 if una else 2


def _con(a: dict, b: dict, dicha: dict) -> dict:
    """El insumo con la cantidad dicha. Sin unidad, es la que venían diciendo («800», después de 500 cc y 300 cc)."""
    unidad = dicha["unidad"] or (a["unidad"] if a["unidad"] == b["unidad"] else None)
    return {**a, "dosis_ha": dicha["dosis_ha"], "cantidad": dicha["cantidad"], "unidad": unidad}


def _medida(insumo: dict, *, convertida: bool = False) -> tuple[str, Decimal, str | None]:
    """Si es la dosis o el total, cuánto y en qué unidad (convertida: los cc en litros y los gramos en kilos)."""
    clave = "dosis_ha" if insumo.get("dosis_ha") is not None else "cantidad"
    unidad = insumo.get("unidad") or insumo.get("unidad_producto") or (insumo.get("nuevo") or {}).get("unidad")
    otra, factor = prod_bot.CONVERSION.get(unidad, (unidad, Decimal(1))) if convertida else (unidad, Decimal(1))
    return clave, Decimal(insumo[clave]) * factor, otra


def _iguales(a: dict, b: dict) -> bool:
    return _medida(a, convertida=True) == _medida(b, convertida=True)


def _cuanto(insumo: dict) -> str:
    clave, cuanto, unidad = _medida(insumo)
    return prod_bot.fmt_cantidad(cuanto, unidad, por_ha=clave == "dosis_ha")


def _sumados(a: dict, b: dict) -> dict | None:
    """Uno solo con la suma, en la unidad en que se dijeron. None si no se pueden sumar."""
    convertir = _medida(a)[2] != _medida(b)[2]
    (clave, x, unidad), (otra, y, otra_unidad) = (_medida(i, convertida=convertir) for i in (a, b))
    if (clave, unidad) != (otra, otra_unidad):
        return None
    return {**a, clave: format(x + y, "f"), "unidad": unidad}
