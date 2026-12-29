"""Consultas por lote del bot: «¿cuándo arrancó la siembra en el lote 3?», «¿cuándo se fumigó en La Loma?»,
«¿qué se hizo en el lote 5 este mes?» (RB-17, RB-18, RB-25; decisiones del 15/12/2026).

El modelo solo elige la pregunta, el lote o campo dicho, el tipo de labor y el período. Las cargas salen de
micampo.operaciones.historial, la misma operación de GET /api/lotes/{id}/historial.

- Dónde: un nombre suelto se busca primero como campo (todos sus lotes: «el lote de Gutiérrez» con un campo
  Gutiérrez) y, si no hay campo con ese nombre, como lote (con la misma búsqueda que las cargas de labores).
- Un campo nombrado a medias («Lote Acosta» con un campo «Julio Acosta») vale si no hay un lote con ese nombre y es
  uno solo. Se pueden nombrar varios lotes juntos («las 80 y las 130 de Acosta»), con las mismas reglas que una labor en
  varios lotes; si falta uno, se dice cuál (log del 26/12/2026).
- Si el lote es ambiguo, no existe o no se nombra («este lote»), el bot ayuda a hacer la consulta completa; no
  queda una pregunta pendiente (el estado de conversación para consultas queda para más adelante).
- En «¿qué se hizo?» de un lote entran las lluvias de sus zonas y la general (RF-35, pedido del 29/12/2026); si no tiene
  zona, las de todo el establecimiento.
- Sin período, «¿qué se hizo?» son los últimos 60 días o, en un lote, desde su última cosecha si es más reciente (pedido
  de Maxi del 29/12/2026). En un campo o varios lotes, los 60 días: cada lote se cosecha en otra fecha.
- Sin importes: los costos son otra consulta (RB-18).
"""
import re
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID

import psycopg

from micampo.bot.cargas.comun import fmt_numero
from micampo.bot.cargas.labor import Labor as CargaLabor
from micampo.bot.cargas.labor import _campos_llamados
from micampo.bot.textos import normalizar
from micampo.fechas import MESES, formatear_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import labores as op_labores
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.granos import inicio_ultima_cosecha, que_fue
from micampo.operaciones.historial import Entrada, historial, zonas_de_lotes
from micampo.operaciones.lluvias import DiaDeZonas, lluvia_de_zonas, resumen_lluvia
from micampo.operaciones.silobolsas import con_rotulo

PREGUNTAS = ("cuando_arranco", "ultimas", "que_se_hizo")
TIPOS = ("siembra", "pulverizacion", "fertilizacion", "carpidor", "disco", "rastra_cadena", "rolo_picador",
         "rolo_desterronador", "carpida", "otra")
MAX_LINEAS = 10
MAX_ULTIMAS = 3
MAX_LOTES = 10
DIAS_POR_DEFECTO = 60
DESDE_SIEMPRE = date(2000, 1, 1)

FALTA_LOTE = ("¿De qué lote? Preguntame de nuevo con el nombre del lote o del campo, por ejemplo «¿qué se hizo en "
              "el lote 3 este mes?».")
CUAL = "¿Cuál? Respondé con el número o el nombre."
POR_ID = "id:"           # el lote elegido de una lista: lo pone el sistema, nunca el modelo

NO_ENTENDI_LABOR = ("¿De qué labor? Preguntame de nuevo con la labor, por ejemplo «¿cuándo arrancó la siembra en el "
                    "lote 3?».")

# (singular, plural) de cada tipo, como se dice en la respuesta. Todos femeninos: «cargada».
_NOMBRES = {"siembra": ("siembra", "siembras"), "pulverizacion": ("pulverización", "pulverizaciones"),
            "fertilizacion": ("fertilización", "fertilizaciones"),
            "carpidor": ("pasada de carpidor", "pasadas de carpidor"), "disco": ("pasada de disco", "pasadas de disco"),
            "rastra_cadena": ("pasada de rastra", "pasadas de rastra"),
            "rolo_picador": ("pasada de rolo picador", "pasadas de rolo picador"),
            "rolo_desterronador": ("pasada de rolo desterronador", "pasadas de rolo desterronador"), "carpida": ("carpida", "carpidas"),
            "otra": ("labor", "labores")}
_UNIDAD_HA = {"l": "l/ha", "kg": "kg/ha", "bolsa": "bolsas/ha", "unidad": "unidades/ha", "semilla": "semillas/ha"}
_RELLENO = {"el", "la", "los", "las", "de", "del", "en", "lote", "lotes", "campo", "estancia", "potrero"}
_TODO = {"establecimiento", "todo", "todos", "toda", "todas", "general", "campos", "lotes", "mis", "los", "en"}
_HA_DICHAS = re.compile(r"(?<=\d)\s*(?:hect[aá]reas?|has?|hts?)\b", re.IGNORECASE)      # «las 80 hectáreas» es el lote «las 80»
_SIN_NOMBRE = {"este", "esta", "ese", "esa", "aquel", "aquella", "mismo", "misma", "ahi", "aca"}


@dataclass(frozen=True)
class Lugar:
    lote_ids: list[UUID]
    en: str                  # «el Lote 3 (La Loma)», «Sánchez (La Loma)», «La Loma»
    de: str                  # «del Lote 3 (La Loma)», «de La Loma»
    es_campo: bool           # varios lotes: cada línea dice de qué lote es
    todo: bool = False       # todo el establecimiento (no se nombró ningún lote ni campo)


def _clave(texto: str | None) -> str:
    """Sin artículos ni las palabras lote o campo: «el lote de Gutiérrez» y «Gutiérrez» son lo mismo."""
    palabras = normalizar(texto or "").split()
    while palabras and palabras[0] in _RELLENO:
        palabras.pop(0)
    return " ".join(palabras)


def _limpio(texto) -> str | None:
    return " ".join(texto.split()) if isinstance(texto, str) and texto.strip() else None


class Elegir(str):
    """Una respuesta que ofrece lotes para elegir (logs del 15/12/2026: el productor contestaba «el lote molino del
    campo Casa» y no se entendía). El texto es la lista numerada; si el bot no puede quedar esperando la elección
    (hay una carga sin confirmar), usa `sin_elegir`, que pide la consulta completa."""
    opciones: list[tuple[str, str]]          # (nombre como se muestra, lote_id)
    sin_elegir: str


def _elegir(intro: str, posibles, nombre: dict, sin_elegir: str) -> str:
    if not 1 < len(posibles) <= MAX_LOTES:
        return sin_elegir
    e = Elegir("\n".join([intro, *(f"{k}. {nombre[l.id]}" for k, l in enumerate(posibles, 1)), CUAL]))
    e.opciones = [(nombre[l.id], str(l.id)) for l in posibles]
    e.sin_elegir = sin_elegir
    return e


def _lugar_lote(lote, campo: str, pares) -> Lugar:
    nombre = CargaLabor._nombre_lote(lote.nombre, campo, pares)
    if normalizar(lote.nombre).startswith("lote"):
        return Lugar([lote.id], f"el {nombre}", f"del {nombre}", False)
    return Lugar([lote.id], nombre, f"de {nombre}", False)


def _lugar_campos(campos) -> Lugar | str:
    """Todos los lotes de un campo (o de varios con el mismo nombre)."""
    ids = [l.id for c in campos for l in c.lotes]
    if not ids:
        return f"«{campos[0].nombre}» no tiene lotes cargados."
    return Lugar(ids, campos[0].nombre, f"de {campos[0].nombre}", True)


def _lugar_varios(elegidos: list, campos, pares) -> Lugar:
    """Varios lotes nombrados juntos. Si son todos los de un campo, es el campo."""
    if len(elegidos) == 1:
        return _lugar_lote(elegidos[0], next(c for l, c in pares if l.id == elegidos[0].id), pares)
    ids = {l.id for l in elegidos}
    entero = [c for c in campos if {l.id for l in c.lotes} == ids]
    if entero:
        return _lugar_campos(entero)
    nombres = [CargaLabor._nombre_lote(l.nombre, c, pares) for l, c in pares if l.id in ids]
    dichos = ", ".join(nombres[:-1]) + f" y {nombres[-1]}"
    return Lugar([l.id for l, _ in pares if l.id in ids], dichos, f"de {dichos}", True)


def _ejemplo(lote, campo: str, pregunta: str) -> str:
    articulo = "el " if normalizar(lote.nombre).startswith("lote") else ""
    return f"«{pregunta} {articulo}{lote.nombre} de {campo}?»"


def _generico(texto: str | None) -> bool:
    """«el campo», «los lotes», «el establecimiento», «todos los campos»: ningún lugar en particular."""
    return bool(texto) and not set(normalizar(texto).split()) - _RELLENO - _TODO


def resolver_lugar(conn: psycopg.Connection, lote_dicho, campo_dicho, *, falta: str = FALTA_LOTE,
                   pregunta: str = "¿qué se hizo en", todo: bool = False) -> Lugar | str:
    """El lote o el campo de la consulta, o el texto para responder si no se puede saber cuál es. `falta` es la
    respuesta si no se nombra ninguno; `pregunta`, cómo empieza el ejemplo de consulta completa. Con `todo`, no
    nombrar ninguno (o decir «el campo», «todos los lotes») es todo el establecimiento; «este lote» sin nombre
    sigue siendo `falta`: no se adivina."""
    campos = listar_campos(conn)                     # sin los archivados, como en las cargas (RF-01)
    pares = [(l, c.nombre) for c in campos for l in c.lotes]
    nombre = {l.id: CargaLabor._nombre_lote(l.nombre, c, pares) for l, c in pares}
    todos = sorted((l for l, _ in pares), key=lambda l: normalizar(nombre[l.id]))
    if isinstance(lote_dicho, str) and lote_dicho.startswith(POR_ID):    # elegido de una lista
        par = next(((l, c) for l, c in pares if str(l.id) == lote_dicho[len(POR_ID):]), None)
        return _lugar_lote(*par, pares) if par else falta
    lote_d, campo_d = _limpio(lote_dicho), _limpio(campo_dicho)
    if lote_d and not campo_d and set(normalizar(lote_d).split()) - _RELLENO <= _SIN_NOMBRE:
        if len(pares) == 1:                          # un solo lote: no hace falta nombrarlo
            return _lugar_lote(*pares[0], pares)
        return _elegir(falta.split("?")[0] + "?", todos, nombre, falta)     # «este lote»: no hay nombre para buscar
    genericos = [x for x in (lote_d, campo_d) if x and _generico(x)]
    if genericos and len(genericos) == len([x for x in (lote_d, campo_d) if x]):
        lote_d = campo_d = None                      # «en el campo», «en todos los lotes»
    if not lote_d and not campo_d:
        if len(pares) == 1:                          # un solo lote: no hace falta nombrarlo
            return _lugar_lote(*pares[0], pares)
        if todo and pares:
            return Lugar([l.id for l, _ in pares], "el establecimiento", "del establecimiento", True, todo=True)
        return _elegir(falta.split("?")[0] + "?", todos, nombre, falta)
    if lote_d and campo_d:
        dicho, encontrados = f"{lote_d} de {campo_d}", CargaLabor._buscar_lote(pares, lote_d, campo_d)
    else:
        dicho = lote_d or campo_d
        clave = _clave(dicho)
        del_campo = [c for c in campos if clave and _clave(c.nombre) == clave]
        if del_campo:                                # primero como campo: todos sus lotes
            return _lugar_campos(del_campo)
        encontrados = CargaLabor._buscar_lote(pares, dicho, None)
    if len(encontrados) == 1:
        lote = encontrados[0]
        return _lugar_lote(lote, next(c for l, c in pares if l.id == lote.id), pares)
    if encontrados:
        posibles = sorted(encontrados, key=lambda l: normalizar(nombre[l.id]))
        primero = posibles[0]
        return _elegir(f"Hay más de un «{dicho}»:", posibles, nombre, (
            f"Hay más de un «{dicho}»: {', '.join(nombre[l.id] for l in posibles)}. Preguntame de nuevo con el "
            f"campo, por ejemplo {_ejemplo(primero, next(c for l, c in pares if l.id == primero.id), pregunta)}."))
    if lote_d:                                       # «las 80 y las 130», «80 hectáreas y 130 hectáreas»
        sin_ha = _HA_DICHAS.sub("", lote_d)
        uno = CargaLabor._buscar_lote(pares, sin_ha, campo_d) if sin_ha != lote_d else []
        varios, falta_uno = (uno, None) if len(uno) == 1 else CargaLabor._varios_lotes(pares, sin_ha, campo_d)
        if varios:
            return _lugar_varios(varios, campos, pares)
        dicho = falta_uno or dicho
    if not (lote_d and campo_d):                     # «Lote Acosta», y el campo es «Julio Acosta»
        llamados = _campos_llamados([c.nombre for c in campos], _clave(dicho))
        if len(llamados) == 1:
            return _lugar_campos([c for c in campos if c.nombre == llamados[0]])
    texto = f"No encontré «{dicho}» entre tus lotes ni tus campos."
    if 0 < len(pares) <= MAX_LOTES:
        return _elegir(f"{texto} ¿Es alguno de estos?", todos, nombre,
                       texto + " Tus lotes: " + ", ".join(sorted(nombre.values(), key=normalizar)) + ".")
    return texto


# Respuestas -----------------------------------------------------------------------------------------------------

def _mm(valor) -> str:
    return fmt_numero(valor, 1)


def _linea(e: Entrada, lugar: Lugar, lotes_nombre: dict) -> str:
    """Una carga en una línea: fecha, el lote si la consulta es de un campo, y qué se hizo (sin importes)."""
    if e.tipo == "lluvia":
        return f"- {_fecha(e.fecha)}: llovieron {_mm(e.lluvia.mm)} mm (en {e.lluvia.punto or 'el establecimiento'})."
    donde = f", {lotes_nombre[(e.labor or e.desmonte or e.silobolsa or e.grano).lote_id]}" if lugar.es_campo else ""
    if e.tipo == "desmonte":
        return f"- {_fecha(e.fecha)}{donde}: Desmonte de {fmt_numero(e.desmonte.ha)} ha."
    if e.tipo == "silobolsa":
        s = e.silobolsa
        return f"- {_fecha(e.fecha)}{donde}: {con_rotulo(s.nombre)}, {fmt_numero(s.kg / 1000, 3)} t de {s.cultivo.lower()}."
    if e.tipo == "grano":
        return f"- {_fecha(e.fecha)}{donde}: {que_fue(e.grano)}."
    l = e.labor
    que = l.tipo_labor_nombre + (f" ({l.descripcion})" if l.descripcion else "")
    texto = f"- {_fecha(e.fecha)}{donde}: {que}, {fmt_numero(l.ha)} ha."
    servicio = op_labores.servicio(l.tipo_labor, l.contratado)
    if servicio:
        texto += f" {servicio}."
    if l.insumos:
        texto += " " + ", ".join(f"{i.producto}: {fmt_numero(i.dosis_ha, 3)} {_UNIDAD_HA.get(i.unidad, i.unidad)}"
                                 for i in l.insumos) + "."
    return texto


def _linea_de_zonas(d: DiaDeZonas) -> str:
    donde = ("en el establecimiento" if not d.puntos else f"en {d.zonas[0]}" if len(d.zonas) == 1 else
             f"promedio de {' y '.join(d.zonas)}" if d.zonas else f"promedio de {d.puntos} puntos")
    sin_medir = f"; sin medición en {' ni en '.join(d.sin_medir)}" if d.sin_medir else ""
    return f"- {_fecha(d.fecha)}: llovieron {_mm(d.mm)} mm ({donde}{sin_medir})."


def _lineas(conn, entradas: list[Entrada], lugar: Lugar, nombres: dict) -> list[str]:
    """Un renglón por carga; la lluvia de un día promediada entre varios puntos, en uno solo. Si todos los lotes tienen las
    mismas zonas, la lluvia es la de esas zonas; si tienen distintas, va cada medición con su lugar, sin promediar."""
    lineas, vistos = [], set()
    fechas = [e.fecha for e in entradas if e.tipo == "lluvia"]
    grupos = set() if lugar.todo or not fechas else set(zonas_de_lotes(conn, lugar.lote_ids).values())
    if any(grupos):
        por_dia = {d.fecha: d for d in lluvia_de_zonas(conn, min(fechas), max(fechas), grupos)[next(iter(grupos))]}
        for e in entradas:
            if e.tipo != "lluvia" or len(grupos) > 1:
                lineas.append(_linea(e, lugar, nombres))
            elif e.fecha not in vistos:
                vistos.add(e.fecha)
                lineas.append(_linea_de_zonas(por_dia[e.fecha]))
        return lineas
    lluvia = resumen_lluvia(conn, min(fechas), max(fechas)) if fechas else None
    mm = dict(lluvia.dias) if lluvia else {}
    for e in entradas:
        if e.tipo == "lluvia":
            puntos = lluvia.puntos.get(e.fecha, 0)
            if puntos > 1:
                if e.fecha not in vistos:
                    vistos.add(e.fecha)
                    lineas.append(f"- {_fecha(e.fecha)}: llovieron {_mm(mm[e.fecha])} mm (promedio de {puntos} puntos).")
                continue
        lineas.append(_linea(e, lugar, nombres))
    return lineas


def _fecha(d: date) -> str:
    return f"{d.day}/{d.month}/{d.year}"


def _rango(desde: date, hasta: date) -> str:
    return f"del {desde.day}/{desde.month} al {hasta.day}/{hasta.month}" if desde != hasta \
        else f"el {desde.day}/{desde.month}"


def _nombres_lotes(conn, con_campo: bool = False) -> dict:
    """El nombre de cada lote en las líneas; en todo el establecimiento, con el campo si hace falta."""
    pares = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]
    return {l.id: CargaLabor._nombre_lote(l.nombre, c, pares) if con_campo else l.nombre for l, c in pares}


def responder(conn: psycopg.Connection, eleccion: dict, referencia: date, periodo) -> tuple[str, dict]:
    """`periodo` ya resuelto (micampo.bot.consultas.Periodo), o None si no se dijo."""
    pregunta = eleccion.get("pregunta") if eleccion.get("pregunta") in PREGUNTAS else "que_se_hizo"
    tipo = eleccion.get("tipo_labor") if eleccion.get("tipo_labor") in TIPOS else None
    detalle = {"consulta": "historial", "pregunta": pregunta, "tipo_labor": tipo,
               "lote": eleccion.get("lote"), "campo": eleccion.get("campo")}
    if pregunta == "cuando_arranco" and tipo is None:
        return NO_ENTENDI_LABOR, {**detalle, "resultado": "sin_labor"}
    lugar = resolver_lugar(conn, eleccion.get("lote"), eleccion.get("campo"), todo=True)
    if isinstance(lugar, str):
        return lugar, {**detalle, "resultado": "sin_lugar"}
    detalle["lote_ids"] = [str(i) for i in lugar.lote_ids]
    try:
        if pregunta == "cuando_arranco":
            return _cuando_arranco(conn, lugar, tipo, referencia, detalle)
        if pregunta == "ultimas":
            return _ultimas(conn, lugar, tipo, periodo, referencia, detalle)
        return _que_se_hizo(conn, lugar, tipo, periodo, referencia, detalle)
    except ErrorValidacion:                          # un tipo de labor que la base no tiene
        return NO_ENTENDI_LABOR, {**detalle, "resultado": "sin_labor"}


def _cuando_arranco(conn, lugar: Lugar, tipo: str, referencia: date, detalle: dict) -> tuple[str, dict]:
    """La primera labor de ese tipo en el ciclo abierto (o en preparación) del lote."""
    singular = _NOMBRES[tipo][0]
    labores = historial(conn, lugar.lote_ids, DESDE_SIEMPRE, referencia, tipo_labor=tipo, ciclo_abierto=True)
    if not labores:
        return (f"No hay {singular} cargada en el ciclo abierto {lugar.de}.", {**detalle, "resultado": "ninguna"})
    primera = labores[-1].labor
    en_lote = f" en el {primera.lote}" if lugar.es_campo else ""
    texto = f"La {singular} en {lugar.en} arrancó el {formatear_fecha(primera.fecha)}{en_lote} (ciclo {primera.ciclo})."
    return texto, {**detalle, "resultado": "primera", "labor_id": str(primera.id), "fecha": primera.fecha.isoformat()}


def _ultimas(conn, lugar: Lugar, tipo: str | None, periodo, referencia: date, detalle: dict) -> tuple[str, dict]:
    plural = _NOMBRES[tipo][1] if tipo else "labores"
    desde, hasta = (periodo.desde, periodo.hasta) if periodo else (DESDE_SIEMPRE, referencia)
    labores = historial(conn, lugar.lote_ids, desde, hasta, tipo_labor=tipo) if tipo else \
        [e for e in historial(conn, lugar.lote_ids, desde, hasta) if e.tipo == "labor"]
    cuando = f" {periodo.nombre}" if periodo else ""
    if not labores:
        return f"No hay {plural} cargadas en {lugar.en}{cuando}.", {**detalle, "resultado": "ninguna"}
    nombres = _nombres_lotes(conn, lugar.todo)
    lineas = [_linea(e, lugar, nombres) for e in labores[:MAX_ULTIMAS]]
    return (f"Últimas {plural} en {lugar.en}{cuando}:\n" + "\n".join(lineas),
            {**detalle, "resultado": "ultimas", "ids": [str(e.id) for e in labores[:MAX_ULTIMAS]]})


def _lluvias_sumadas(conn, lugar: Lugar, desde: date, hasta: date) -> str:
    """Todas las lluvias en un renglón: las de las zonas de esos lotes o, sin zona, las del establecimiento."""
    grupos = set() if lugar.todo else set(zonas_de_lotes(conn, lugar.lote_ids).values())
    if any(grupos):
        por_grupo = [[d.mm for d in dias if d.mm > 0] for dias in lluvia_de_zonas(conn, desde, hasta, grupos).values()]
        totales = sorted(sum(mm) for mm in por_grupo)
        if totales[0] != totales[-1]:
            return f"- Lluvias: entre {_mm(totales[0])} y {_mm(totales[-1])} mm, según el lote."
        total, cuantos = totales[0], max(len(mm) for mm in por_grupo)
    else:
        r = resumen_lluvia(conn, desde, hasta)
        total, cuantos = r.total_mm, len(r.dias)
    return f"- Lluvias: {_mm(total)} mm en {cuantos} día{'' if cuantos == 1 else 's'}."


def _que_se_hizo(conn, lugar: Lugar, tipo: str | None, periodo, referencia: date, detalle: dict) -> tuple[str, dict]:
    antes = ""
    if periodo is None:
        desde, hasta, nombre = referencia - timedelta(days=DIAS_POR_DEFECTO - 1), referencia, \
            f"en los últimos {DIAS_POR_DEFECTO} días"
        cosecha = inicio_ultima_cosecha(conn, lugar.lote_ids[0], hasta) if len(lugar.lote_ids) == 1 else None
        if cosecha and cosecha > desde:
            desde, nombre = cosecha, "desde la última cosecha"
            mes = MESES[(desde - timedelta(days=1)).month - 1]
            donde = re.sub(r" \((.+)\)$", r" de \1", lugar.en)              # «el Lote 3 (La Loma)», como se pregunta
            antes = f"\nPara ver lo de antes, preguntame por un mes: «¿qué se hizo en {donde} en {mes}?»."
    else:
        desde, hasta, nombre = periodo.desde, periodo.hasta, periodo.nombre
    entradas = historial(conn, lugar.lote_ids, desde, hasta, tipo_labor=tipo, todas_las_lluvias=lugar.todo)
    rango = _rango(desde, hasta)
    detalle = {**detalle, "desde": desde.isoformat(), "hasta": hasta.isoformat(), "cargas": len(entradas)}
    if not entradas:
        return f"No hay cargas en {lugar.en} {nombre} ({rango}).{antes}", detalle
    nombres = _nombres_lotes(conn, lugar.todo)
    lineas = _lineas(conn, entradas, lugar, nombres)
    if periodo is None and len(lineas) > MAX_LINEAS:         # que las lluvias de dos meses no tapen lo que se hizo
        otras = [e for e in entradas if e.tipo != "lluvia"]
        if len(otras) < len(entradas):
            lineas = _lineas(conn, otras, lugar, nombres)
            lineas = [*lineas[:MAX_LINEAS - 1], _lluvias_sumadas(conn, lugar, desde, hasta), *lineas[MAX_LINEAS - 1:]]
    mas = len(lineas) - MAX_LINEAS
    return (f"En {lugar.en} {nombre} ({rango}):\n" + "\n".join(lineas[:MAX_LINEAS])
            + (f"\nY {mas} más en el panel." if mas > 0 else "") + antes, detalle)
