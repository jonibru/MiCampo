"""De qué zona de lluvia es una ubicación mandada por WhatsApp (RF-35, RF-46, RB-07; pedido del 30/12/2026).

Se guarda en la zona y la heredan sus campos: así no hay que mandar una por campo. La respuesta, escrita o por audio, la leen
reglas fijas, sin modelo. Se guarda siempre con un «Sí» a «¿La guardo en la zona X?», también si se eligió por el número o por el
nombre exacto (dueño, 30/12/2026). Si se nombra un campo, se propone su zona.
"""
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from micampo.bot import textos
from micampo.bot.cargas.comun import NUMEROS, elegido, tiene_todo
from micampo.bot.consulta_lote import CUAL
from micampo.operaciones.campos import Campo
from micampo.operaciones.puntos_lluvia import Punto, Zona, clave, sonido, suena_igual

PALABRAS_NOMBRE = 6
# Lo que rodea al nombre en una respuesta («esta es la ubicación del campo de Gustavo»). Cualquier otra palabra de más
# («llovieron 20 en Rivas») quiere decir que el mensaje no es la respuesta.
_MARCO = set("""a aca ahi al alli bueno campo che dale de del dije ehm eh el en era es esa ese esta este esto favor gracias guarda
guardala guardalo guardar la las lo los mande mando me mm numero ok opcion para pertenece ponela por punto queda seria si te
ubicacion va y zona corresponde lugar""".split())
_DESPUES = {"por", "favor", "gracias", "dale", "ok", "che", "eh"}
_NIEGA = {"no", "ni", "tampoco"}
_NO_Y_SIGUE = re.compile(r"^\s*no\s*[,.;:]\s*(?=\S)", re.IGNORECASE)      # «No, es la de Rivas»


@dataclass(frozen=True)
class Pregunta:
    """Lo que se pregunta y cómo se lee la respuesta: `opciones`, los ids de la lista numerada; `propuesta`, el del «Sí»."""
    texto: str
    opciones: list[str] = field(default_factory=list)
    propuesta: str | None = None


@dataclass(frozen=True)
class Lugar:
    """Lo que puede haber nombrado la persona: zonas o, si no, campos."""
    zonas: Sequence[Punto | Zona] = ()
    campos: Sequence[Campo] = ()


def _unir(*listas: Sequence[Punto | Zona]) -> list[Punto | Zona]:
    """Las zonas de todas las listas, sin repetir y en ese orden."""
    return list({z.id: z for lista in listas for z in lista}.values())


def _y(nombres: Sequence[str]) -> str:
    return nombres[0] if len(nombres) == 1 else f"{', '.join(nombres[:-1])} y {nombres[-1]}"


def de_cual(zonas: Sequence[Punto | Zona], inicio: str = textos.UBICACION_DE_CUAL) -> Pregunta:
    return Pregunta("\n".join([inicio, *(f"{k}. {z.nombre}" for k, z in enumerate(zonas, 1)), CUAL]), [str(z.id) for z in zonas])


def preguntar(zonas: Sequence[Punto | Zona]) -> Pregunta:
    if len(zonas) == 1:
        return Pregunta(textos.UBICACION_DE_UNA.format(zona=zonas[0].nombre), propuesta=str(zonas[0].id))
    return de_cual(zonas)


def _plano(texto: str) -> str:
    """Sin acentos ni signos, y con los números en cifras («Zona dos» es «zona 2»)."""
    return " ".join(str(NUMEROS.get(p, p)) for p in textos.normalizar(texto).split())


def _finales(palabras: list[str]) -> list[str]:
    """Lo dicho, sacando de a una las palabras que van delante del nombre. Solo las de delante: en «La Loma Este», «este» es
    parte del nombre."""
    finales = [" ".join(palabras)]
    while palabras and palabras[0] in _MARCO:
        palabras = palabras[1:]
        finales.append(" ".join(palabras))
    return [f for f in finales if f]


def _formas(nombre: str) -> set[str]:
    """Las maneras de decir ese nombre entero: «Lo de Pérez» es «Pérez» y «Campo Casa» es «Casa»."""
    corto = _plano(clave(nombre))
    return {_plano(nombre), corto, re.sub(r"^(?:campo|zona) (?=.)", "", corto)}


def _sin_repetir(dicho: str) -> str:
    """Sin el arranque repetido de una palabra («Lasar-Lasarzuk»)."""
    palabras = dicho.split()
    return " ".join(p for p, sigue in zip(palabras, [*palabras[1:], ""]) if not (len(p) >= 3 and sonido(sigue).startswith(sonido(p))))


def _en_otra(zona: Punto, campos: Sequence[Campo]) -> list[Campo]:
    """Los campos que se llaman como la zona y están en otra."""
    suenan = {sonido(f) for f in _formas(zona.nombre)}
    return [c for c in campos if suenan & {sonido(f) for f in _formas(c.nombre)} and {z.id for z in c.zonas} - {zona.id}]


def leer(texto: str, zonas: Sequence[Punto], campos: Sequence[Campo], opciones: Sequence[Punto]) -> Lugar | None:
    """Las zonas o los campos que puede nombrar la respuesta, o None si no nombra ninguno o dice algo más. Nunca alcanza para
    guardar: con una sola zona se pide el «Sí» y con varias se pregunta cuál."""
    texto = _NO_Y_SIGUE.sub("", texto)
    k = elegido(texto, len(opciones))
    if k is not None:                            # el número solo es el de la lista, salvo que una zona se llame así
        return Lugar(_unir([opciones[k]], [z for z in zonas if _plano(z.nombre) == _plano(texto)]))
    dichas = set(textos.normalizar(texto).split())
    if dichas & _NIEGA:
        return None
    dijo_campo = "campo" in dichas
    dijo_zona = "zona" in dichas and not dijo_campo

    # Primero con todo lo dicho («Don Che»); recién si nadie se llama así, sin la cortesía del final («Rivas, gracias»).
    palabras = _plano(texto).split()
    while True:
        finales = set(_finales(palabras))
        las, los = ([x for x in lista if _formas(x.nombre) & finales] for lista in (zonas, campos))
        if las or los or not palabras or palabras[-1] not in _DESPUES:
            break
        palabras = palabras[:-1]
    if not finales:
        return None
    dicho = _sin_repetir(min(finales, key=len))
    k = elegido(dicho, len(opciones))
    if dijo_zona:
        los = []
    if dijo_campo and los:
        return Lugar(campos=los)
    numero = [opciones[k]] if k is not None else []          # «la zona 3»: la opción 3 y también la que se llama Zona 3
    if las or numero:
        otros = _unir(*(c.zonas for c in (los if numero else []))) + _unir(*(c.zonas for z in las for c in _en_otra(z, campos) if not dijo_zona))
        return Lugar(_unir(las, numero, otros))
    if los:
        return Lugar(campos=los)
    if len(dicho.split()) > PALABRAS_NOMBRE:
        return None
    for parecido in (lambda nombre: any(suena_igual(f, dicho) for f in _formas(nombre)),
                     lambda nombre: tiene_todo(set(dicho.split()), [_plano(nombre)])):
        las, los = ([x for x in lista if parecido(x.nombre)] for lista in (zonas, campos))
        if los and not dijo_zona and (dijo_campo or not las):
            return Lugar(campos=los)
        if las:
            return Lugar(las)
    return None


def confirmar(lugar: Lugar, zonas: Sequence[Punto]) -> Pregunta:
    """La pregunta que sigue: el «Sí» para una zona, o cuál de varias."""
    if len(lugar.zonas) > 1:
        return de_cual(lugar.zonas, textos.UBICACION_AMBIGUA)
    if lugar.zonas:
        return preguntar(lugar.zonas)
    nombres = _y([c.nombre for c in lugar.campos])
    suyas = _unir(*(c.zonas for c in lugar.campos))
    if len(suyas) == 1 and all(c.zonas for c in lugar.campos):
        estan = "está" if len(lugar.campos) == 1 else "están"
        return Pregunta(textos.UBICACION_DEL_CAMPO.format(campo=nombres, estan=estan, zona=suyas[0].nombre), propuesta=str(suyas[0].id))
    if suyas:
        return de_cual(suyas, textos.UBICACION_CAMPO_VARIAS.format(campo=nombres))
    return de_cual(zonas, textos.UBICACION_CAMPO_SIN_ZONA.format(campo=nombres))


def guardada(zona: Punto, campos: Sequence[Campo], habia: bool) -> str:
    """Qué se guardó y qué campos la usan: el que tiene una propia sigue con esa."""
    suyos = [c for c in campos if zona.id in {z.id for z in c.zonas}]
    usan, propias = [c.nombre for c in suyos if c.ubicacion is None], [c.nombre for c in suyos if c.ubicacion is not None]
    partes = [f"Listo, {'cambié' if habia else 'guardé'} la ubicación de la zona {zona.nombre}."]
    if usan:
        partes.append(f"La {'usa' if len(usan) == 1 else 'usan'} {_y(usan)}.")
    if propias:
        partes.append(f"{_y(propias)} {'sigue' if len(propias) == 1 else 'siguen'} con su ubicación propia.")
    if not suyos:
        partes.append("Todavía no tiene campos: elegilos en el panel, en Zonas de lluvia.")
    else:
        partes.append(f"Ya podés preguntarme «¿cuándo puedo fumigar en {suyos[0].nombre}?».")
    return " ".join(partes)


def buscar(zonas: Sequence[Punto], zona_id: str | UUID | None) -> Punto | None:
    return next((z for z in zonas if str(z.id) == str(zona_id)), None)
