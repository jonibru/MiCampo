"""Comparaciones del bot: «¿cuál lote rindió más?», «rinde promedio del girasol por variedad», «los que tuvieron cipermetrina
¿rindieron más?», «¿cuál me dejó más plata, en porcentaje de lo que gasté?» (pedido de Maxi del 29/12/2026; RB-17, RB-18).

El modelo elige qué se mide (`medida`), cómo se agrupa (`agrupar`), el orden, el producto y el grano, tal como se dijeron. Los
números salen de micampo.operaciones.analisis.

- El primer renglón contesta: quién ganó y con cuánto, o el promedio.
- El rinde, los kilos, la humedad y el costo por tonelada nunca mezclan granos: cada uno va aparte.
- Con y sin un insumo dice los lotes de cada lado y avisa que puede haber otras diferencias: no es un ensayo.
- Los lotes sin algún dato no entran en la cuenta, y se dice cuáles son. En el margen por lote, también los sembrados sin cosechar.
"""
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from micampo.bot import consulta_gasto, consulta_lote
from micampo.bot.cargas.comun import fmt_numero, fmt_plata
from micampo.bot.cargas.labor import Labor as CargaLabor
from micampo.bot.cargas.productos import los_que_coinciden
from micampo.bot.textos import normalizar
from micampo.operaciones import analisis as op
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.comun import ve_costos, ve_todo
from micampo.operaciones.productos import buscar_productos, listar_productos

AGRUPAR = ("lote", "campo", "cultivo", "variedad", "insumo", "tenencia", "campana")
ORDENES = ("mayor", "menor")
_SEPARA = re.compile(r"\s+(?:y|e|o|u|contra|vs\.?|con)\s+|,", re.IGNORECASE)
MAX_LINEAS = 12
MAX_NOMBRES = 5
SIN_VARIEDAD = "Sin la variedad anotada"
OTRAS_DIFERENCIAS = "Ojo: es una comparación simple; también influyen el suelo, la lluvia y la fecha de siembra."
FALTA_INSUMO = "Decime con qué insumo, por ejemplo «¿los lotes con cipermetrina rindieron más que los que no?»."
SIN_PERMISO_MARGEN = "No tenés permiso para ver los márgenes. Pedile al dueño que te los habilite."
SIN_PERMISO_COSTOS = "No tenés permiso para ver los costos. Pedile al dueño que te los habilite."
CATEGORIAS = {"herbicida": "herbicidas", "insecticida": "insecticidas", "fungicida": "fungicidas",
              "fertilizante": "fertilizantes", "coadyuvante": "coadyuvantes"}
NO_MEZCLA = ("rinde", "kilos", "humedad", "costo_tonelada")   # sumar granos distintos no dice nada

# Cómo empieza el renglón que dice quién ganó: (el que más, el que menos)
_GANO = {"rinde": ("rindió", "rindió"), "kilos": ("dio más kilos", "dio menos kilos"),
         "humedad": ("salió más húmedo", "salió más seco"), "guardado": ("más grano tiene guardado", "menos grano tiene guardado"),
         "vendido": ("más grano tiene vendido", "menos grano tiene vendido"),
         "margen": ("más plata dejó", "menos plata dejó"), "margen_ha": ("más dejó por ha", "menos dejó por ha"),
         "margen_pct": ("más dejó sobre lo que costó", "menos dejó sobre lo que costó"),
         "gasto": ("más gasto lleva", "menos gasto lleva"), "gasto_ha": ("más gasto lleva por ha", "menos gasto lleva por ha"),
         "costo_tonelada": ("más caro salió por tonelada", "más barato salió por tonelada")}
_TITULO = {"rinde": "Rinde", "kilos": "Kilos cosechados", "humedad": "Humedad", "guardado": "Grano sin vender", "vendido": "Grano vendido",
           "margen": "Margen", "margen_ha": "Margen por ha", "margen_pct": "Margen sobre los costos", "gasto": "Gasto",
           "gasto_ha": "Gasto por ha", "costo_tonelada": "Costo por tonelada"}
_POR = {"lote": "por lote", "campo": "por campo", "cultivo": "por grano", "variedad": "por variedad", "tenencia": "en propios y alquilados",
        "campana": "por campaña"}


@dataclass(frozen=True)
class _Grupo:
    nombre: str
    filas: list[op.Fila]
    valor: Decimal


def _entero(n: Decimal) -> Decimal:
    return n.quantize(Decimal(1), ROUND_HALF_UP)


def _t(kg: Decimal) -> str:
    return f"{fmt_numero(kg / 1000, 3)} t"


def _usd(n: Decimal) -> str:
    return fmt_plata(_entero(n), "USD") if n >= 0 else f"pérdida de {fmt_plata(-_entero(n), 'USD')}"


def _fmt(medida: str, valor: Decimal, unidad: str | None = None) -> str:
    if medida == "rinde":
        return f"{fmt_numero(valor / 100, 1)} qq/ha" if unidad == "qq" else f"{fmt_numero(valor)} kg/ha"
    if medida in ("kilos", "guardado", "vendido"):
        return _t(valor)
    if medida == "humedad":
        return f"{fmt_numero(valor, 1)}%"
    if medida == "margen_pct":
        return f"{fmt_numero(_entero(valor))}%" if valor >= 0 else f"pérdida del {fmt_numero(-_entero(valor))}%"
    return _usd(valor) + {"margen_ha": " por ha", "gasto_ha": " por ha", "costo_tonelada": " por tonelada"}.get(medida, "")


def _juntar(nombres: list[str]) -> str:
    if len(nombres) > MAX_NOMBRES:
        return f"{', '.join(nombres[:MAX_NOMBRES])} y {len(nombres) - MAX_NOMBRES} más"
    return " y ".join([", ".join(nombres[:-1]), nombres[-1]] if len(nombres) > 1 else nombres)


def _los_productos(conn: psycopg.Connection, dicho: str) -> tuple[str, set] | None:
    """Los del establecimiento que son lo dicho: una categoría («insecticida») o un nombre, marca o alias."""
    buscado = normalizar(dicho)
    categoria = next((k for k, v in CATEGORIAS.items() if buscado in (k, normalizar(v))), None)
    if categoria:
        return CATEGORIAS[categoria], {e.producto_id for e, _ in listar_productos(conn) if e.categoria == categoria}
    encontrados = [e for e in los_que_coinciden(conn, dicho, buscar_productos(conn, dicho)) if e.producto_id]
    if not encontrados:
        return None
    return _juntar([e.nombre for e in encontrados]), {e.producto_id for e in encontrados}


def _de_la_variedad(filas: list[op.Fila], dicho: str) -> list[str]:
    """Las variedades sembradas que son lo dicho: «el 861» es ACA 861; «los ACA y los SYN», todas las de esas marcas."""
    todas = sorted({v for f in filas for v in f.variedades})
    salida = []
    for parte in _SEPARA.split(dicho):
        palabras = {p for p in normalizar(parte).split() if p not in ("el", "la", "los", "las", "del", "de", "semilla", "variedad")}
        de = {v: set(normalizar(v).split()) for v in todas}
        salida += ([v for v in todas if de[v] <= palabras]                         # el nombre entero
                   or [v for v in todas if any(any(map(str.isdigit, p)) for p in de[v] & palabras)]     # el número
                   or [v for v in todas if palabras and palabras <= de[v]])        # la marca
    return list(dict.fromkeys(salida))


def _las_semillas(conn: psycopg.Connection, variedades: list[str]) -> tuple[str, set]:
    """Las semillas de esas variedades, para comparar los lotes que las llevaron con los demás. El nombre puede no decir la variedad."""
    return _juntar(variedades), {f[0] for f in conn.execute(
        "select id from producto where establecimiento_id = app.establecimiento_id() and categoria = 'semilla' "
        "and coalesce(variedad, nombre) = any(%s)", (variedades,)).fetchall()}


def _nombres_de_lotes(conn: psycopg.Connection) -> dict:
    pares = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]
    return {l.id: CargaLabor._nombre_lote(l.nombre, c, pares) for l, c in pares}


def _agrupar(filas: list[op.Fila], por: str, nombres: dict, insumo: tuple[str, set] | None) -> dict[str, list[op.Fila]]:
    ciclos = defaultdict(set)
    for f in filas:
        ciclos[f.lote_id].add(f.ciclo)

    def clave(f: op.Fila) -> str:
        if por == "campo":
            return f.campo
        if por in ("cultivo", "campana"):
            return f.ciclo
        if por == "variedad":
            return " con ".join(f.variedades) or SIN_VARIEDAD
        if por == "insumo":
            return f"Con {insumo[0]}" if f.productos & insumo[1] else f"Sin {insumo[0]}"
        if por == "tenencia":
            return "Sin definir si es propio o alquilado" if f.propio is None else "Propios" if f.propio else "Alquilados"
        nombre = nombres.get(f.lote_id, f.lote)      # con dos cultivos, uno por cada uno: sumados no se sabe cuál dejó qué
        return f"{nombre}, {f.ciclo}" if len(ciclos[f.lote_id]) > 1 else nombre
    grupos = defaultdict(list)
    for f in filas:
        grupos[clave(f)].append(f)
    return grupos


def _detalle(g: _Grupo, medida: str, por: str, nombres: dict, con_grano: bool, unidad: str | None) -> str:
    """Un renglón: el valor pedido y lo que ayuda a leerlo."""
    kg, ha = op.medir(g.filas, "kilos"), sum((f.ha for f in g.filas), Decimal(0))
    extras = []
    if medida == "rinde":
        extras.append(f"{_t(kg)} en {fmt_numero(ha)} ha")
    elif medida == "kilos":
        extras.append(_fmt("rinde", op.medir(g.filas, "rinde"), unidad))
    elif medida == "margen":
        cuesta = sum((f.cuesta for f in g.filas), Decimal(0))
        extras.append(f"{_fmt('margen_ha', op.medir(g.filas, 'margen_ha'))}; entran {_usd(g.valor + cuesta)} y cuesta {_usd(cuesta)}")
    elif medida in ("margen_ha", "margen_pct"):
        cuesta = sum((f.cuesta for f in g.filas), Decimal(0))
        extras.append(f"queda{'' if op.medir(g.filas, 'margen') >= 0 else ' una'} {_usd(op.medir(g.filas, 'margen'))} y costó {_usd(cuesta)}")
    elif medida == "gasto":
        extras.append(_fmt("gasto_ha", op.medir(g.filas, "gasto_ha")))
        extras.append(f"{_usd(sum((f.insumos_usd for f in g.filas), Decimal(0)))} en insumos")
    elif medida in ("guardado", "vendido"):
        extras.append(f"de {_t(kg)}")
    grano = f", {g.filas[0].ciclo}" if con_grano and por == "lote" and not g.nombre.endswith(f", {g.filas[0].ciclo}") else ""
    quienes = f": {_juntar([f.lote for f in g.filas])}" if por not in ("lote", "campo") else ""
    n = f" ({len(g.filas)} lote{'s' if len(g.filas) > 1 else ''}{quienes})" if por != "lote" else ""
    return f"- {g.nombre}{grano}: {_fmt(medida, g.valor, unidad)}{', ' + ', '.join(extras) if extras else ''}{n}"


def _gana(grupos: list[_Grupo], medida: str, por: str, menor: bool, unidad: str | None) -> str:
    """«El que más rindió fue Lote 1, con 2.200 kg/ha.»"""
    primero, valor = grupos[0], _fmt(medida, grupos[0].valor, unidad)
    iguales = [g.nombre for g in grupos if _fmt(medida, g.valor, unidad) == valor]
    if len(iguales) > 1:
        return f"Empatan {_juntar(iguales)}, con {valor}."
    que = _GANO[medida][menor]
    if medida == "rinde":
        que = f"{'menos' if menor else 'más'} {que}"
    articulo = {"variedad": "La variedad que", "campo": "El campo que", "cultivo": "El grano que", "campana": "La campaña que"}.get(por, "El que")
    if por == "tenencia":
        return f"Los que {_plural(que)} fueron los {primero.nombre.lower()}, con {valor}." if primero.filas[0].propio is not None else ""
    return f"{articulo} {que} fue {primero.nombre}, con {valor}."


def _plural(que: str) -> str:
    return " ".join({"rindió": "rindieron", "dejó": "dejaron", "dio": "dieron", "tiene": "tienen", "lleva": "llevan", "salió": "salieron",
                     "húmedo": "húmedos", "seco": "secos", "caro": "caros", "barato": "baratos"}.get(p, p) for p in que.split())


def _con_y_sin(con: _Grupo, sin: _Grupo, medida: str, unidad: str | None) -> str:
    """«Con Boro rindieron 300 kg/ha más (un 20%).»"""
    a, b = con.valor, sin.valor
    if _fmt(medida, a, unidad) == _fmt(medida, b, unidad):
        return f"{con.nombre} y sin dieron lo mismo: {_fmt(medida, a, unidad)}."
    verbo = {"rinde": "rindieron", "humedad": "salieron con", "margen_ha": "dejaron", "margen_pct": "dejaron", "gasto_ha": "llevan gastados",
             "costo_tonelada": "costaron"}.get(medida, "suman")
    diferencia = f"{fmt_numero(abs(a - b), 1)} puntos" if medida in ("humedad", "margen_pct") else _fmt(medida, abs(a - b), unidad)
    pct = f" (un {fmt_numero(_entero(abs(a - b) / b * 100))}%)" if b > 0 and medida not in ("humedad", "margen_pct") else ""
    return f"{con.nombre} {verbo} {diferencia} {'más' if a > b else 'menos'}{pct}."


def _bloque(titulo: str | None, filas: list[op.Fila], medida: str, por: str, orden: str | None, nombres: dict, insumo, unidad) -> list[str]:
    grupos = [_Grupo(nombre, suyas, op.medir(suyas, medida)) for nombre, suyas in _agrupar(filas, por, nombres, insumo).items()]
    grupos = [g for g in grupos if g.valor is not None]
    menor = orden == "menor"
    # El margen de abajo para arriba no cambia; el grupo «sin definir» o «sin variedad» no compite: va al final.
    grupos.sort(key=lambda g: (g.nombre == SIN_VARIEDAD or g.nombre.startswith("Sin definir"), g.valor if menor else -g.valor))
    con_grano = len({f.ciclo for f in filas}) > 1
    varios = [f for g in grupos for f in g.filas]
    lineas = [f"{titulo}:"] if titulo else []
    if por == "insumo":
        con = next((g for g in grupos if g.nombre.startswith("Con ")), None)
        sin = next((g for g in grupos if g is not con), None)
        if con and sin:
            lineas.append(_con_y_sin(con, sin, medida, unidad))
        elif grupos:
            lineas.append(f"No hay con qué comparar: {'todos los lotes llevaron ' if con else 'ningún lote llevó '}{insumo[0]}.")
    else:
        compiten = [g for g in grupos if not (g.nombre == SIN_VARIEDAD or g.nombre.startswith("Sin definir"))]
        if len(compiten) > 1:
            lineas.append(_gana(compiten, medida, por, menor, unidad))
    detalles = [_detalle(g, medida, por, nombres, con_grano, unidad) for g in grupos[:MAX_LINEAS]]
    if len(grupos) > MAX_LINEAS:
        detalles.append(f"Y {len(grupos) - MAX_LINEAS} más en el panel.")
    if len(varios) > 1 and len(grupos) > 1 and not (con_grano and medida in ("humedad", "margen_ha", "gasto_ha", "margen_pct")):
        total = op.medir(varios, medida)
        suma = medida in ("margen", "gasto", "kilos", "guardado", "vendido")
        que = "Total" if medida in ("margen", "gasto") else "En total" if suma else "Promedio de todos"
        if total is not None:                    # el promedio, arriba: muchas veces es lo que se preguntó
            detalles.insert(len(detalles) if suma else 0, f"{que}: {_fmt(medida, total, unidad)}")
    return lineas + detalles


def _de_un_grano(filas: list[op.Fila], medida: str, orden: str | None, nombres: dict, unidad) -> list[str]:
    """«Rinde promedio de Soja 2026/27: 2.200 kg/ha», y cada lote abajo."""
    suma = medida in ("kilos", "guardado", "vendido", "margen", "gasto")
    grupo = _Grupo("", filas, op.medir(filas, medida))
    primero = _detalle(grupo, medida, "lote", nombres, False, unidad).removeprefix("- : ")
    que = "total" if suma else "promedio"
    lineas = [f"{_TITULO[medida]} {que} de {filas[0].ciclo}: {primero}."]
    if len(filas) > 1:
        lineas += [x for x in _bloque("Por lote", filas, medida, "lote", orden, nombres, None, unidad) if not x.startswith(("Total:", "En total:", "Promedio de todos:"))]
    else:
        lineas.append(f"Es de un solo lote: {nombres.get(filas[0].lote_id, filas[0].lote)}.")
    return lineas


def _sin_dato(filas: list[op.Fila], medida: str, nombres: dict) -> list[str]:
    fuera = [nombres.get(f.lote_id, f.lote) for f in filas if op.medir([f], medida) is None]
    if not fuera:
        return []
    que = "la humedad" if medida == "humedad" else "datos para la cuenta (se cargan en el panel: Más, «Cuentas de rendimiento»)"
    return [f"No {'entran' if len(fuera) > 1 else 'entra'} {_juntar(fuera)}: falta{'n' if que.startswith('datos') else ''} {que}."]


def _sin_cosechar(sembrados: list[op.Fila], filas: list[op.Fila], nombres: dict) -> list[str]:
    """Los lotes de los mismos granos y campañas que todavía no se cosecharon: si no, «todos los lotes» parecen ser menos."""
    ciclos = {(f.cultivo_id, f.anio) for f in filas}
    faltan = [nombres.get(f.lote_id, f.lote) for f in sembrados if (f.cultivo_id, f.anio) in ciclos]
    if not faltan:
        return []
    return [f"Todavía sin cosechar: {_juntar(faltan)}. Para lo que {'pueden' if len(faltan) > 1 else 'puede'} dejar, preguntame por "
            "ese lote, por ejemplo «¿cuánto me deja el lote 3?»."]


def responder(conn: psycopg.Connection, eleccion: dict, referencia: date) -> tuple[str, dict]:
    detalle = {"consulta": "comparacion", **{k: eleccion.get(k) for k in ("medida", "agrupar", "orden", "producto", "cultivo", "lote", "campo")}}
    medida = eleccion.get("medida") if eleccion.get("medida") in op.MEDIDAS else "rinde"
    por = eleccion.get("agrupar") if eleccion.get("agrupar") in AGRUPAR else "lote"
    if por in ("insumo", "tenencia", "variedad"):    # con distintas hectáreas de cada lado, el total no dice cuál anduvo mejor
        medida = {"margen": "margen_ha", "gasto": "gasto_ha", "kilos": "rinde"}.get(medida, medida)
    if medida in op.DE_MARGEN and not ve_todo(conn) or por == "tenencia" and not ve_todo(conn):         # RB-18
        return SIN_PERMISO_MARGEN, {**detalle, "resultado": "sin_permiso"}
    if medida in op.DE_GASTO and not ve_costos(conn):
        return SIN_PERMISO_COSTOS, {**detalle, "resultado": "sin_permiso"}
    cultivo = consulta_gasto._cultivo(conn, eleccion.get("cultivo"))
    if isinstance(cultivo, str):
        return cultivo, {**detalle, "resultado": "sin_cultivo"}
    anio = consulta_gasto._anio(eleccion, referencia)
    if anio == "error":
        return "No entendí de qué campaña. Probá, por ejemplo: «¿cuál lote rindió más en la 2025/26?».", {**detalle, "resultado": "sin_campana"}
    nombra_los_sembrados = medida in ("margen", "margen_ha", "margen_pct") and por == "lote" and not eleccion.get("producto")
    filas = op.filas(conn, con_margen=medida in op.DE_MARGEN, sembrados=medida in op.DE_GASTO or nombra_los_sembrados)
    if cultivo:
        filas = [f for f in filas if f.cultivo_id == cultivo[0]]
    donde = ""
    if eleccion.get("lote") or eleccion.get("campo"):
        lugar = _lugares(conn, eleccion)
        if isinstance(lugar, str):
            return lugar, {**detalle, "resultado": "sin_lugar"}
        if lugar is not None:
            filas = [f for f in filas if f.lote_id in lugar[0]]
            donde = f" en {lugar[1]}" if len(lugar[0]) == 1 or por not in ("lote", "campo") else ""
    sembrados = [f for f in filas if f.resultado is None] if nombra_los_sembrados else []
    if nombra_los_sembrados:                     # solo se nombran: no eligen la campaña ni entran en la cuenta
        filas = [f for f in filas if f.resultado is not None]
    if anio is not None:
        filas = [f for f in filas if f.anio == anio]
    elif por != "campana":
        filas = op.ultimas(filas)
    if not filas:
        que = f" de {cultivo[1].lower()}" if cultivo else ""
        return f"No hay {'ningún lote' if medida in op.DE_GASTO else 'ninguna cosecha'}{que} cargad{'o' if medida in op.DE_GASTO else 'a'}{donde}.", {**detalle, "resultado": "ninguna"}
    nombres, insumo, dicho = _nombres_de_lotes(conn), None, " ".join(str(eleccion.get("producto") or "").split())
    if dicho:
        variedades = _de_la_variedad(filas, dicho)
        if variedades and por != "insumo" or por == "variedad" and variedades:
            filas, por = [f for f in filas if set(f.variedades) & set(variedades)], "variedad" if por == "insumo" else por
            donde += f", {_juntar(variedades)}" if por != "variedad" else ""
        elif por == "variedad":
            hay = sorted({v for f in filas for v in f.variedades})
            return (f"No hay cosechas con la variedad «{dicho}». " + (f"Las que hay: {_juntar(hay)}." if hay else
                    "Las siembras cargadas no tienen la variedad: se toma de la semilla que se carga en la siembra.")), {
                        **detalle, "resultado": "sin_variedad"}
        else:
            por, insumo = "insumo", _los_productos(conn, dicho) or (_las_semillas(conn, variedades) if variedades else None)
            if insumo is None or not insumo[1]:
                return (f"No tengo cargado ningún producto «{dicho}», así que no puedo separar los lotes que lo llevaron.",
                        {**detalle, "resultado": "sin_producto"})
    elif por == "insumo":
        return FALTA_INSUMO, {**detalle, "resultado": "sin_producto"}
    unidad = "qq" if eleccion.get("rinde_unidad") == "qq" else None
    con_dato = [f for f in filas if op.medir([f], medida) is not None]
    if por == "campana" and not cultivo and len({f.cultivo_id for f in con_dato}) > 1:
        por_grano = True
    else:
        por_grano = medida in NO_MEZCLA or por in ("variedad", "insumo")
    lineas = []
    if con_dato:
        partes = defaultdict(list)
        for f in con_dato:
            partes[(f.cultivo if por in ("campana", "cultivo") else f.ciclo) if por_grano and por != "cultivo" else ""].append(f)
        titulo = f"{_TITULO[medida]} {_POR.get(por, 'con y sin ' + insumo[0] if insumo else '')}{donde}"
        if por == "insumo":                      # el grano que está de un solo lado no se puede comparar
            comparables = {g: suyas for g, suyas in partes.items() if len({bool(f.productos & insumo[1]) for f in suyas}) == 2}
            partes = comparables or partes
            con_dato = [f for suyas in partes.values() for f in suyas]
        if len(partes) == 1:
            grano = next(iter(partes)) or (con_dato[0].ciclo if len({f.ciclo for f in con_dato}) == 1 else "")
            titulo += f", {grano}" if grano else ""
            if por == "cultivo" and len({f.ciclo for f in con_dato}) == 1:      # de un solo grano: el promedio y cada lote
                lineas = _de_un_grano(con_dato, medida, eleccion.get("orden"), nombres, unidad)
            else:
                lineas = _bloque(titulo, con_dato, medida, por, eleccion.get("orden"), nombres, insumo, unidad)
        else:
            lineas = [f"{titulo}:"]
            for grano, suyas in partes.items():
                lineas += ["", *_bloque(grano, suyas, medida, por, eleccion.get("orden"), nombres, insumo, unidad)]
            lineas.append("")
        if por == "campana" and len({f.anio for f in con_dato}) == 1:
            lineas.append("Es la única campaña con cosecha cargada: todavía no hay con qué comparar.")
        if por == "variedad" and any(len(f.variedades) > 1 for f in con_dato):
            lineas.append("Los lotes con dos variedades van aparte: no se sabe cuánto rindió cada una.")
        if por == "variedad" and any(not f.variedades for f in con_dato):
            lineas.append("Para que entren los que faltan, cargá la semilla con su variedad en la siembra.")
        if medida == "costo_tonelada":
            lineas.append("Cuenta labores, insumos, cosecha, flete y alquiler.")
        if por == "insumo" and len({bool(f.productos & insumo[1]) for f in con_dato}) == 2:
            lineas.append(OTRAS_DIFERENCIAS)
        if medida in op.DE_MARGEN + op.DE_GASTO and (n := [f.lote for f in con_dato if f.incompletas]):
            lineas.append(f"Ojo: hay costos incompletos en {'todos los lotes' if len(n) == len(con_dato) > 1 else _juntar(n)}.")
        if medida in op.DE_GASTO:
            lineas.append("Es lo cargado hasta ahora en labores, insumos y embolsado.")
        elif any(not f.cerrado for f in con_dato):
            lineas.append("Es con lo cosechado hasta ahora" + ("; lo que no se vendió va al precio de referencia." if medida in op.DE_MARGEN
                                                               and medida != "costo_tonelada" else "."))
    lineas += _sin_dato(filas, medida, nombres) + _sin_cosechar(sembrados, filas, nombres)
    while lineas and not lineas[0]:
        lineas.pop(0)
    return "\n".join(lineas), {**detalle, "resultado": "comparacion", "lotes": len(con_dato)}


def _lugares(conn: psycopg.Connection, eleccion: dict) -> tuple[set, str] | str | None:
    """Los lotes de lo que se nombró. A diferencia de las otras consultas, acepta varios campos: «Sánchez o Belgrano»."""
    lote, campo = eleccion.get("lote"), eleccion.get("campo")
    solo = campo if campo and not lote else lote if lote and not campo else None
    if solo and not str(solo).startswith(consulta_lote.POR_ID):
        partes = [p.strip() for p in _SEPARA.split(solo) if p.strip()]
        if len(partes) > 1:
            lugares = [consulta_lote.resolver_lugar(conn, None, p, pregunta="¿cuánto rindió", todo=True) for p in partes]
            if all(isinstance(x, consulta_lote.Lugar) for x in lugares):
                return {i for x in lugares for i in x.lote_ids}, _juntar([x.en for x in lugares])
    lugar = consulta_lote.resolver_lugar(conn, lote, campo, pregunta="¿cuánto rindió", todo=True)
    if isinstance(lugar, str):
        return lugar
    return None if lugar.todo else (set(lugar.lote_ids), lugar.en)
