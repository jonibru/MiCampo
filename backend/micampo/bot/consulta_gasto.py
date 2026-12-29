"""Consulta de gasto del bot: «¿cuánto se va gastando en el lote 3?», «¿cuánto llevo gastado en la campaña de soja
26/27?», «¿cuánto se gastó en el lote 3 el año pasado?», «pasame los costos totales del establecimiento esta
campaña», «los costos de este mes del lote molino», «comparame la soja de este año con la del año pasado» (RB-17,
RB-18, HU-07, HU-08; decisiones y pedido del 15/12/2026).

El modelo solo elige el lote o el campo, el cultivo, la campaña, el período y con qué comparar, tal como se
dijeron. Los números salen de micampo.operaciones.gastos, la misma operación del panel (GET /api/lotes/{id}/gasto,
/api/campanas/gasto, /api/establecimiento/gasto y /api/gasto).

- Siempre el total y el costo por ha, también en cada línea (por labor, por lote, por grano).
- En los audios se dice "la campaña", "el año" o el cultivo más que "el ciclo": "el año pasado" es la campaña
  anterior; "este año" o "esta campaña", la actual (año agrícola de mayo a abril, RF-39).
- Un lote sin campaña ni cultivo: el ciclo en curso o, si no tiene, el último cerrado. Un campo: cada lote.
- Un cultivo: su campaña (cada grano por separado, RF-39).
- Sin lote, campo ni cultivo («los costos totales», «el establecimiento»): el gasto del establecimiento en la
  campaña, con cada grano, los lotes en preparación, los desmontes y lo usado de silobolsas,
  repuestos y otros (RN-15, RN-18, RF-19). El gasoil no suma: el precio de
  cada labor ya lo incluye (decisión del 21/12/2026).
- Con período («este mes»): lo cargado en esas fechas, del lugar o de todo el establecimiento.
- Con comparar: dos campañas del mismo lote, cultivo o establecimiento, lado a lado y por ha.
- Un total (de un lote, un campo con un solo grano, una campaña, un período o el establecimiento): el total, por ha
  y abajo cuánto es de insumos y cuánto de servicios, sin las labores ni los productos (pedido del 26/12/2026).
- Si piden el desglose (`desglose`, pedido del 26/12/2026): de un lote, un campo, un grano, un período o todo el establecimiento, el servicio de
  cada labor y los insumos usados con su cantidad, o una sola de las dos partes si preguntan por esa. Sin fechas: para
  eso está el historial. En un campo con granos distintos o al comparar: los dos importes en cada línea.
- Lote ambiguo, inexistente o «este lote» sin nombre: se ayuda a hacer la consulta completa.
- Con el IVA prendido, el de los insumos va en un renglón aparte, abajo: los totales no lo suman (pedido del 26/12/2026).
  No va al comparar ni donde no hay un total.
- El desmonte de un lote es gasto del establecimiento (RN-18): se aclara aparte, no suma al lote.
- Las labores con costo incompleto suman lo que tienen; se dice cuáles son y qué les falta.
- Solo dueño o encargado con costos habilitados; si no, se responde que no tiene permiso (HU-08).
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import psycopg

from micampo.bot import consulta_lote
from micampo.bot.cargas.comun import fmt_numero, fmt_plata
from micampo.bot.cargas.labor import Labor as CargaLabor
from micampo.bot.textos import normalizar
from micampo.operaciones import gastos as op
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.iva import Iva

CAMPANAS = ("actual", "anterior", "anio")
COMPARAR = ("anterior", "anio")
DESGLOSES = ("todo", "servicios", "insumos")
MAX_LINEAS = 10
MAX_RUBROS = 6
MAX_INSUMOS = 10
MAX_PENDIENTES = 5
PREGUNTA = "¿cuánto se gastó en"

FALTA_LOTE_O_CAMPANA = ("¿De qué lote o campaña? Preguntame de nuevo con el lote o el cultivo, por ejemplo «¿cuánto "
                        "se gastó en el lote 3?» o «¿cuánto llevo gastado en la soja 2026/27?».")
NO_ENTENDI_CAMPANA = ("No entendí de qué campaña. Probá, por ejemplo: «¿cuánto llevo gastado en la soja 2026/27?» o "
                      "«¿cuánto se gastó en el lote 3 el año pasado?».")
NO_ENTENDI_COMPARAR = ("No entendí con qué campaña comparar. Probá, por ejemplo: «comparame el gasto del lote 3 con "
                       "el del año pasado».")
COMPARAR_CAMPO = ("Para comparar decime un lote, un cultivo o todo el establecimiento, por ejemplo «comparame la "
                  "soja de esta campaña con la del año pasado».")


def _usd(valor: Decimal) -> str:
    return fmt_plata(valor, "USD")


def _fecha(d: date) -> str:
    return f"{d.day}/{d.month}/{d.year}"


def _campana_nombre(anio: int) -> str:
    return f"{anio}/{(anio + 1) % 100:02d}"


def _anio_valido(anio, actual: int) -> int | None:
    if isinstance(anio, int) and not isinstance(anio, bool) and 0 <= anio < 100:   # «la 26/27»: dos cifras
        anio += 2000
    if not isinstance(anio, int) or isinstance(anio, bool) or not 2000 <= anio <= actual:
        return None
    return anio


def _anio(eleccion: dict, referencia: date) -> int | None | str:
    """El año en que empieza la campaña dicha, None si no se dijo, o "error" si no tiene sentido."""
    campana = eleccion.get("campana")
    actual = op.campana_actual(referencia)
    if campana == "actual":
        return actual
    if campana == "anterior":
        return actual - 1
    if campana == "anio":
        anio = _anio_valido(eleccion.get("anio"), actual)
        return "error" if anio is None else anio
    return None


def _contra(eleccion: dict, anio: int, referencia: date) -> int | None | str:
    """La campaña con la que se compara, None si no se pidió comparar, o "error"."""
    comparar = eleccion.get("comparar")
    if comparar not in COMPARAR:
        return None
    if comparar == "anterior":
        return anio - 1
    otro = _anio_valido(eleccion.get("anio_comparar"), op.campana_actual(referencia))
    return "error" if otro is None or otro == anio else otro


def _cultivo(conn: psycopg.Connection, dicho) -> tuple | str | None:
    """(id, nombre) del cultivo dicho; None si no se dijo; el texto para responder si no se conoce."""
    texto = " ".join(dicho.split()) if isinstance(dicho, str) and dicho.strip() else None
    if texto is None:
        return None
    todos = conn.execute("select id, nombre from cultivo order by nombre").fetchall()
    palabras = normalizar(texto).split()
    for cid, nombre in todos:
        if normalizar(nombre) in palabras or normalizar(nombre) == normalizar(texto):
            return cid, nombre
    nombres = [n for _i, n in todos]
    lista = ", ".join(nombres[:-1]) + f" y {nombres[-1]}" if len(nombres) > 1 else "".join(nombres)
    return f"No conozco el cultivo «{texto}». Los cultivos son {lista}."


def _ciclo(g: op.GastoCiclo) -> str:
    """«Soja 2026/27», «Soja 2025/26 (cerrado el 10/4/2026)» o «ciclo en preparación». Que está en curso se
    sobreentiende: no se dice (pedido del 26/12/2026)."""
    if g.estado == "en_preparacion":
        return "ciclo en preparación" if g.cultivo is None else f"{g.ciclo} (en preparación)"
    return f"{g.ciclo} (cerrado el {_fecha(g.fecha_cierre)})" if g.estado == "cerrado" else g.ciclo


def _por_ha(x, ha=None) -> str:
    """« (US$ 21,9/ha en 105 ha)»; vacío si no hay ha."""
    valor, ha = (x.total_ha_usd, x.ha_limpias) if ha is None else (x.total_ha_usd, ha)
    if valor is None:
        return ""
    return f" ({_usd(valor)}/ha en {fmt_numero(ha)} ha)"


def _ha(valor: Decimal | None) -> str:
    return f" ({_usd(valor)}/ha)" if valor is not None else ""


def _composicion(x, desglose: bool = False, ha: Decimal | None = None) -> str:
    """«Insumos US$ 800, servicios US$ 1.500 y embolsado US$ 150.»; solo lo que no es cero. Con `desglose` (lo
    pidieron), insumos y servicios van siempre, aunque sean cero, y con su costo por ha si hay `ha`."""
    partes = [f"{n} {_usd(v)}{_ha(op._por_ha(v, ha)) if desglose and ha is not None else ''}"
              for n, v, fijo in (("insumos", x.insumos_usd, True), ("servicios", x.servicios_usd, True),
                                 ("embolsado", x.embolsado_usd, False)) if v or (desglose and fijo)]
    if not partes:
        return ""
    texto = ", ".join(partes[:-1]) + f" y {partes[-1]}" if len(partes) > 1 else partes[0]
    return texto[:1].upper() + texto[1:] + "."


@dataclass(frozen=True)
class _Suma:
    """Insumos, servicios y embolsado de varios ciclos o campañas."""
    insumos_usd: Decimal
    servicios_usd: Decimal
    embolsado_usd: Decimal


def _sumar(partes) -> _Suma:
    partes = list(partes)
    return _Suma(*(sum((getattr(p, c) for p in partes), Decimal(0))
                   for c in ("insumos_usd", "servicios_usd", "embolsado_usd")))


def _en_linea(x, desglose: str | None, ha: Decimal | None) -> str:
    """El desglose al final del renglón de un lote o de un grano, si lo pidieron."""
    return f". {_composicion(x, True, ha)}" if desglose else ""


_UNIDADES = {"l": ("l", "l"), "kg": ("kg", "kg"), "bolsa": ("bolsa", "bolsas"), "unidad": ("unidad", "unidades"), "m": ("m", "m")}
PEDIR_DETALLE = "Para ver las labores y los insumos, preguntame por un lote o un cultivo."


def _insumo(i: op.InsumoUsado) -> str:
    """«- Glifosato: US$ 800 (200 l)»."""
    uno, varias = _UNIDADES.get(i.unidad, (i.unidad, i.unidad))
    cantidad = "" if i.cantidad is None else f"{fmt_numero(i.cantidad, 1)} {uno if i.cantidad == 1 else varias}"
    if i.sin_precio and not i.total_usd:
        return f"- {i.nombre}: sin precio" + (f" ({cantidad})" if cantidad else "")
    return f"- {i.nombre}: {_usd(i.total_usd)}" + (f" ({cantidad})" if cantidad else "")


def _veces(por_lote: list[int], lotes: int | None) -> str:
    """Cuántas veces se hizo una labor, solo si se repitió en algún lote: «, 2 veces», «, 2 en cada lote» o «, 5 en
    total». `lotes`: los de la consulta, o None si no se sabe."""
    if max(por_lote, default=0) < 2:
        return ""
    if len(por_lote) == 1:
        return f", {por_lote[0]} veces"
    if len(por_lote) == lotes and len(set(por_lote)) == 1:
        return f", {por_lote[0]} en cada lote"
    return f", {sum(por_lote)} en total"


def _partes(x, d: op.DetalleGasto, desglose: str, ha: Decimal, lotes: int | None = None) -> list[str]:
    """Las partes del gasto que se pidieron: «Servicios: …» con cada labor e «Insumos: …» con cada producto."""
    lineas = []
    if desglose != "insumos":
        lineas.append(f"Servicios: {_usd(x.servicios_usd)}{_ha(op._por_ha(x.servicios_usd, ha))}")
        lineas += [f"- {s.nombre}{_veces(s.por_lote, lotes)}: " + ("sin costo cargado" if s.sin_costo and not s.total_usd else
                                        f"{_usd(s.total_usd)}{_ha(op._por_ha(s.total_usd, ha))}") for s in d.servicios]
    if desglose != "servicios":
        lineas.append(f"Insumos: {_usd(x.insumos_usd)}{_ha(op._por_ha(x.insumos_usd, ha))}")
        # Uno solo de más se dice: el renglón «Y 1 más» ocuparía lo mismo.
        corte = MAX_INSUMOS if len(d.insumos) > MAX_INSUMOS + 1 else len(d.insumos)
        lineas += [_insumo(i) for i in d.insumos[:corte]]
        if d.insumos[corte:]:
            resto = sum((i.total_usd for i in d.insumos[corte:]), Decimal(0))
            lineas.append(f"- Y {len(d.insumos) - corte} más: {_usd(resto)}")
    if desglose == "todo" and x.embolsado_usd:
        lineas.append(f"Embolsado: {_usd(x.embolsado_usd)}{_ha(op._por_ha(x.embolsado_usd, ha))}")
    return lineas


def _iva(iva: Iva | None) -> list[str]:
    """«Aparte, IVA de insumos: US$ 630 (21%: US$ 441 y 10,5%: US$ 189).»; vacío si no se muestra o no hay."""
    if iva is None or not iva.lineas:
        return []
    if len(iva.lineas) == 1:
        [x] = iva.lineas
        return [f"Aparte, IVA de insumos: {_usd(x.iva_usd)} ({fmt_numero(x.alicuota)}%)."]
    partes = " y ".join(f"{fmt_numero(x.alicuota)}%: {_usd(x.iva_usd)}" for x in iva.lineas)
    return [f"Aparte, IVA de insumos: {_usd(iva.sumar('iva_usd'))} ({partes})."]


def _detalle_ciclos(conn, ciclos: list[op.GastoCiclo], donde: str, desglose: str, nombres: dict | None) -> str:
    """El desglose de uno o varios lotes con el mismo grano y campaña. Con `nombres`, también el total de cada lote."""
    total, ha = sum((g.total_usd for g in ciclos), Decimal(0)), sum((g.ha_limpias for g in ciclos), Decimal(0))
    por_ha = f" ({_usd(op._por_ha(total, ha))}/ha en {fmt_numero(ha)} ha)" if ha > 0 else ""
    lineas = [f"Gasto {donde}: {_usd(total)}{por_ha}"]
    lineas += _partes(_sumar(ciclos), op.detalle_ciclos(conn, [g.ciclo_id for g in ciclos]), desglose, ha,
                     len({g.lote_id for g in ciclos}))
    if nombres is not None and len(ciclos) > 1 and desglose == "todo":
        lineas.append("Por lote:")
        lineas += [f"- {nombres.get(g.lote_id, g.lote)}: {_usd(g.total_usd)}{_ha(g.total_ha_usd)}"
                   for g in ciclos[:MAX_LINEAS]]
        if len(ciclos) > MAX_LINEAS:
            lineas.append(f"- Y {len(ciclos) - MAX_LINEAS} lotes más en el panel.")
    if desglose != "servicios":
        lineas += _iva(op.iva_ciclos(conn, [g.ciclo_id for g in ciclos]))
    pendientes = sorted((p for g in ciclos for p in g.pendientes), key=lambda p: p.fecha)
    lineas += _ojo(sum(g.incompletas for g in ciclos), pendientes, nombres)
    if len(ciclos) == 1:
        lineas += [t for t in (_desmontes(ciclos[0].desmontes),) if t]
    return "\n".join(lineas)


def _ojo(incompletas: int, pendientes: list[op.Pendiente], nombres: dict | None = None,
         que_pasa: str = "el total puede ser mayor") -> list[str]:
    """El aviso y, por cada labor incompleta, qué le falta (para completarlo en el panel)."""
    if not incompletas:
        return []
    if incompletas == 1:
        lineas = [f"Ojo: 1 labor tiene el costo incompleto; {que_pasa}."]
    else:
        lineas = [f"Ojo: {incompletas} labores tienen el costo incompleto; {que_pasa}."]
    if pendientes:
        lineas[0] = lineas[0][:-1] + ":"
    for p in pendientes[:MAX_PENDIENTES]:
        nombre = nombres.get(p.lote_id, p.lote) if nombres else ""
        lote = f" en {'el ' if normalizar(nombre).startswith('lote') else ''}{nombre}" if nombres else ""
        falta = ", ".join(p.falta[:-1]) + f" y {p.falta[-1]}" if len(p.falta) > 1 else "".join(p.falta)
        lineas.append(f"- {p.tipo_labor} del {_fecha(p.fecha)}{lote}: falta {falta}.")
    if len(pendientes) > MAX_PENDIENTES:
        lineas.append(f"- Y {len(pendientes) - MAX_PENDIENTES} más en el panel.")
    return lineas


def _desmontes(desmontes: list[op.DesmonteDelLote], de: str = "al lote") -> str:
    if not desmontes:
        return ""
    if len(desmontes) == 1:
        d = desmontes[0]
        que = f"el desmonte de {fmt_numero(d.ha)} ha del {_fecha(d.fecha)}: {_usd(d.costo_usd)}"
    else:
        total = sum((d.costo_usd for d in desmontes), Decimal(0))
        ha = sum((d.ha for d in desmontes), Decimal(0))
        que = f"{len(desmontes)} desmontes, {fmt_numero(ha)} ha: {_usd(total)}"
    return f"Aparte, {que}, gasto del establecimiento (no suma {de})."


def _partes_del_total(x) -> str:
    """Abajo de un total: cuánto es de insumos y cuánto de servicios, los dos aunque uno sea cero. Las labores y los
    insumos, uno por uno, solo si los piden (pedido del 26/12/2026)."""
    return _composicion(x, True)


def _detalle_ciclo(g: op.GastoCiclo, donde: str) -> str:
    lineas = [f"Gasto en {donde}, {_ciclo(g)}: {_usd(g.total_usd)}{_por_ha(g)}.", _partes_del_total(g),
              *_iva(g.iva)]
    lineas += _ojo(g.incompletas, g.pendientes)
    lineas += [x for x in (_desmontes(g.desmontes),) if x]
    return "\n".join(lineas)


USADO = "silobolsas, repuestos y otros"


def _usado(x, vineta: str = "- ") -> list[str]:
    """«- Silobolsas, repuestos y otros: US$ 400»: lo usado, gasto del establecimiento (RF-19, 27/12/2026)."""
    if not x.usos:
        return []
    n = x.usos_sin_precio
    if n == x.usos:
        return [f"{vineta}{USADO.capitalize()}: sin precio cargado"]
    ojo = f" ({n} uso{'s' if n > 1 else ''} sin precio: puede ser más)" if n else ""
    return [f"{vineta}{USADO.capitalize()}: {_usd(x.usos_usd)}{ojo}"]


def _nombres_lotes(conn: psycopg.Connection) -> dict:
    """Como se nombra cada lote en las respuestas: con el campo solo si hace falta («Lote 3 (La Loma)»)."""
    pares = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]
    return {l.id: CargaLabor._nombre_lote(l.nombre, c, pares) for l, c in pares}


def _filtro(anio: int | None, cultivo: tuple | None) -> str:
    if cultivo and anio is not None:
        return f" en {cultivo[1]} {_campana_nombre(anio)}"
    if anio is not None:
        return f" en la campaña {_campana_nombre(anio)}"
    return f" en {cultivo[1]}" if cultivo else ""


def _ejemplo_campana(cultivo: str, anio: int) -> str:
    articulo = "el" if normalizar(cultivo) in {"maiz", "trigo", "girasol", "sorgo", "algodon", "trebol"} else "la"
    return f"«¿cuánto llevo gastado en {articulo} {cultivo.lower()} {_campana_nombre(anio)}?»"


def _lugar(conn, lugar: consulta_lote.Lugar, anio, cultivo, desglose, detalle) -> tuple[str, dict]:
    detalle["lote_ids"] = [str(i) for i in lugar.lote_ids]
    cultivo_id = cultivo[0] if cultivo else None
    ciclos = [g for i in lugar.lote_ids for g in op.gasto_lote(conn, i, campana_anio=anio, cultivo_id=cultivo_id)]
    detalle["ciclos"] = [{"ciclo_id": str(g.ciclo_id), "total_usd": str(g.total_usd)} for g in ciclos]
    if not ciclos:
        return f"No hay gastos cargados en {lugar.en}{_filtro(anio, cultivo)}.", {**detalle, "resultado": "ninguno"}
    if len(ciclos) == 1:
        texto = (_detalle_ciclos(conn, ciclos, f"en {lugar.en}, {_ciclo(ciclos[0])}", desglose, None) if desglose
                 else _detalle_ciclo(ciclos[0], lugar.en))
        return texto, {**detalle, "resultado": "ciclo"}
    nombres = _nombres_lotes(conn)
    campanas = {(g.cultivo_id, g.campana_anio) for g in ciclos}
    un_grano = len(campanas) == 1 and None not in next(iter(campanas))
    if lugar.es_campo:
        ciclos.sort(key=lambda g: normalizar(nombres.get(g.lote_id, g.lote)))
    if desglose and un_grano:
        if {g.campo for g in ciclos} == {lugar.en}:          # el título ya dice el campo: no se repite en cada lote
            nombres = {g.lote_id: g.lote for g in ciclos}
        return (_detalle_ciclos(conn, ciclos, f"en {lugar.en}, {ciclos[0].ciclo}", desglose, nombres),
                {**detalle, "resultado": "varios"})
    lineas = [f"Gasto en {lugar.en}, {'por lote' if lugar.es_campo else 'por campaña'}:"]
    lineas += [f"- {nombres.get(g.lote_id, g.lote) + ', ' if lugar.es_campo else ''}{_ciclo(g)}: {_usd(g.total_usd)}"
               f"{_ha(g.total_ha_usd)}{_en_linea(g, desglose, g.ha_limpias)}" for g in ciclos[:MAX_LINEAS]]
    if len(ciclos) > MAX_LINEAS:
        lineas.append(f"Y {len(ciclos) - MAX_LINEAS} más en el panel.")
    if un_grano:
        total = sum((g.total_usd for g in ciclos), Decimal(0))
        ha = sum((g.ha_limpias for g in ciclos), Decimal(0))
        por_ha = f" ({_usd(op._por_ha(total, ha))}/ha en {fmt_numero(ha)} ha)" if ha > 0 else ""
        lineas.append(f"Total: {_usd(total)}{por_ha}.")
        lineas.append(_partes_del_total(_sumar(ciclos)))
        lineas += _iva(op.iva_ciclos(conn, [g.ciclo_id for g in ciclos]))
    else:
        con_campana = next((g for g in ciclos if g.cultivo and g.campana_anio), None)
        ejemplo = (f", por ejemplo {_ejemplo_campana(con_campana.cultivo, con_campana.campana_anio)}"
                   if con_campana else "")
        lineas.append(f"No sumo cultivos distintos: para un total, preguntame por la campaña{ejemplo}.")
        if desglose:
            lineas.append(PEDIR_DETALLE)
    pendientes = sorted((p for g in ciclos for p in g.pendientes), key=lambda p: p.fecha)
    lineas += _ojo(sum(g.incompletas for g in ciclos), pendientes, nombres if lugar.es_campo else None)
    return "\n".join(lineas), {**detalle, "resultado": "varios"}


def _campana(conn, anio: int, cultivo: tuple, desglose, detalle) -> tuple[str, dict]:
    c = op.gasto_campana(conn, cultivo[0], anio)
    detalle = {**detalle, "cultivo_id": str(cultivo[0]), "campana_anio": anio, "total_usd": str(c.total_usd)}
    if not c.ciclos:
        return f"No hay lotes con {c.nombre}.", {**detalle, "resultado": "ninguno"}
    nombres = _nombres_lotes(conn)
    if desglose:
        return (_detalle_ciclos(conn, c.ciclos, f"en la campaña {c.nombre}", desglose, nombres),
                {**detalle, "resultado": "campana"})
    n = "1 lote" if len(c.ciclos) == 1 else f"{len(c.ciclos)} lotes"
    lineas = [f"Gasto en la campaña {c.nombre}: {_usd(c.total_usd)}{_por_ha(c)}, en {n}.",
              _partes_del_total(c)]
    lineas += [f"- {nombres.get(g.lote_id, g.lote)}: {_usd(g.total_usd)}{_ha(g.total_ha_usd)}"
               for g in c.ciclos[:MAX_LINEAS]]
    if len(c.ciclos) > MAX_LINEAS:
        lineas.append(f"- Y {len(c.ciclos) - MAX_LINEAS} lotes más en el panel.")
    lineas += _iva(c.iva)
    lineas += _ojo(c.incompletas, c.pendientes, nombres)
    return "\n".join(lineas), {**detalle, "resultado": "campana"}


def _establecimiento(conn, anio: int, desglose, detalle) -> tuple[str, dict]:
    e = op.gasto_establecimiento(conn, anio)
    detalle = {**detalle, "campana_anio": anio, "total_usd": str(e.total_usd), "resultado": "establecimiento"}
    if not e.total_usd and not e.campanas and not e.en_preparacion and not e.incompletas and not e.usos:
        return f"No hay gastos cargados en la campaña {e.nombre}.", {**detalle, "resultado": "ninguno"}
    rango = f"del {_fecha(e.desde)} al {_fecha(e.hasta)}"
    lineas = [f"Gasto del establecimiento en la campaña {e.nombre} ({rango}): {_usd(e.total_usd)}."]
    if desglose:                                 # «¿cuánto gasté en insumos en total?»
        ciclos = [g for c in e.campanas for g in c.ciclos] + e.en_preparacion
        # Con lotes en preparación no hay costo por ha: sus ha no están en las de los cultivos.
        ha = Decimal(0) if any(g.total_usd for g in e.en_preparacion) else e.ha
        lineas += _partes(_sumar(ciclos), op.detalle_ciclos(conn, [g.ciclo_id for g in ciclos]), desglose, ha,
                          len({g.lote_id for g in ciclos}))
        if desglose != "todo":
            lineas += _usado(e, "") + _iva(e.iva) if desglose == "insumos" else []
            return "\n".join(lineas + _ojo(e.incompletas, e.pendientes, _nombres_lotes(conn))), detalle
        lineas.append("Por cultivo:")
    else:
        ciclos = [g for c in e.campanas for g in c.ciclos] + e.en_preparacion
        if ciclos:
            lineas.append(_partes_del_total(_sumar(ciclos)))
    lineas += [f"- {c.nombre}: {_usd(c.total_usd)}{_por_ha(c)}" for c in e.campanas]
    if e.en_preparacion:
        n = "1 lote" if len(e.en_preparacion) == 1 else f"{len(e.en_preparacion)} lotes"
        total = sum((g.total_usd for g in e.en_preparacion), Decimal(0))
        lineas.append(f"- Lotes en preparación: {_usd(total)} ({n})")
    if e.desmontes_usd:
        lineas.append(f"- Desmontes: {_usd(e.desmontes_usd)} ({fmt_numero(e.desmontes_ha)} ha)")
    lineas += _usado(e)
    if e.ha and e.total_ha_usd is not None:
        aparte = [q for q, hay in (("lotes en preparación", e.en_preparacion), ("desmontes", e.desmontes_usd),
                                  (USADO, e.usos_usd)) if hay]
        sin = f", sin contar {' ni '.join(aparte)}" if aparte else ""
        lineas.append(f"Los cultivos: {_usd(e.total_ha_usd)}/ha en {fmt_numero(e.ha)} ha{sin}.")
    lineas += _iva(e.iva)
    lineas += _ojo(e.incompletas, e.pendientes, _nombres_lotes(conn))
    return "\n".join(lineas), detalle


def _periodo(conn, lugar: consulta_lote.Lugar | None, periodo, desglose, detalle) -> tuple[str, dict]:
    ids = lugar.lote_ids if lugar is not None else None
    g = op.gasto_periodo(conn, periodo.desde, periodo.hasta, lote_ids=ids)
    rango = (f"del {periodo.desde.day}/{periodo.desde.month} al {periodo.hasta.day}/{periodo.hasta.month}"
             if periodo.desde != periodo.hasta else f"el {periodo.desde.day}/{periodo.desde.month}")
    donde = f"en {lugar.en}" if lugar is not None else "del establecimiento"
    detalle = {**detalle, "desde": periodo.desde.isoformat(), "hasta": periodo.hasta.isoformat(),
               "total_usd": str(g.total_usd), "resultado": "periodo"}
    if not g.total_usd and not g.labores and not g.desmontes and not g.usos:
        return f"No hay gastos cargados {donde} {periodo.nombre} ({rango}).", {**detalle, "resultado": "ninguno"}
    lineas = [f"Gasto {donde} {periodo.nombre} ({rango}): {_usd(g.total_usd)}{_por_ha(g, g.ha)}."]
    if desglose:
        lineas += _partes(g, op.detalle_periodo(conn, periodo.desde, periodo.hasta, ids), desglose, g.ha,
                          len(ids) if ids is not None else None)
    else:
        lineas += [x for x in (_partes_del_total(g),) if g.insumos_usd or g.servicios_usd or g.embolsado_usd]
    if lugar is None and g.desmontes_usd:
        lineas.append(f"- Desmontes: {_usd(g.desmontes_usd)}")
    if desglose != "servicios":
        # Con la lista de insumos arriba va sin guion: no es uno de ellos ni está en su suma.
        lineas += _usado(g, "" if desglose else "- ") + _iva(g.iva)
    nombres = _nombres_lotes(conn) if lugar is None or lugar.es_campo else None
    lineas += _ojo(g.incompletas, g.pendientes, nombres)
    lineas += [x for x in (_desmontes(g.desmontes, "al lote" if lugar and not lugar.es_campo else "a los lotes"),)
               if x]
    return "\n".join(lineas), detalle


# Comparar (mejora 3) ----------------------------------------------------------------------------------------------

def _diferencia(a: Decimal, b: Decimal) -> str:
    """«US$ 12,4 más (+130,5%)» de a respecto de b."""
    dif = a - b
    if not dif:
        return "lo mismo"
    que = f"{_usd(abs(dif))} {'más' if dif > 0 else 'menos'}"
    if b:
        pct = (dif / b * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)
        que += f" ({'+' if pct > 0 else ''}{fmt_numero(pct, 1)}%)"
    return que


def _comparacion(titulo: str, a: tuple, b: tuple, de: str = "") -> str:
    """a y b: (nombre, total, por ha, ha, rubros, desglose si lo pidieron). `de`: de qué es el costo por ha, si no es de
    todo el total."""
    lineas = [titulo]
    for nombre, total, ha_usd, ha, _r, desglose in (a, b):
        por_ha = f" ({de}{_usd(ha_usd)}/ha en {fmt_numero(ha)} ha)" if ha_usd is not None else ""
        lineas.append(f"- {nombre}: {_usd(total)}{por_ha}{desglose}")
    if a[2] is not None and b[2] is not None:
        lineas.append(f"Por ha: {_diferencia(a[2], b[2])}.")
    else:
        lineas.append(f"En total: {_diferencia(a[1], b[1])}.")
    rubros_a = {r.nombre: r for r in a[4]}
    rubros_b = {r.nombre: r for r in b[4]}
    nombres = list(dict.fromkeys([*rubros_a, *rubros_b]))[:MAX_RUBROS]
    if nombres and a[2] is not None and b[2] is not None:
        lineas.append("Por labor, por ha:")
        cero = Decimal(0)
        for n in nombres:
            va = rubros_a[n].total_ha_usd if n in rubros_a else cero
            vb = rubros_b[n].total_ha_usd if n in rubros_b else cero
            lineas.append(f"- {n}: {_usd(va or cero)} contra {_usd(vb or cero)}")
    return "\n".join(lineas)


def _comparar(conn, lugar, cultivo, anio: int, otro: int, desglose, detalle) -> tuple[str, dict]:
    detalle = {**detalle, "campana_anio": anio, "comparar_con": otro, "resultado": "comparacion"}
    de = ""
    if lugar is not None and lugar.es_campo and not lugar.todo:
        return COMPARAR_CAMPO, {**detalle, "resultado": "sin_lugar"}
    if lugar is not None:
        cultivo_id = cultivo[0] if cultivo else None
        lado = []
        for x in (anio, otro):
            ciclos = op.gasto_lote(conn, lugar.lote_ids[0], campana_anio=x, cultivo_id=cultivo_id)
            if not ciclos:
                return (f"No hay gastos cargados en {lugar.en}{_filtro(x, cultivo)} para comparar.",
                        {**detalle, "resultado": "ninguno"})
            g = ciclos[0]
            lado.append((g.ciclo, g.total_usd, g.total_ha_usd, g.ha_limpias, g.por_labor,
                         _en_linea(g, desglose, g.ha_limpias)))
        titulo = f"Gasto en {lugar.en}, {lado[0][0]} contra {lado[1][0]}:"
    elif cultivo is not None:
        lado = []
        for x in (anio, otro):
            c = op.gasto_campana(conn, cultivo[0], x)
            if not c.ciclos:
                return f"No hay lotes con {c.nombre} para comparar.", {**detalle, "resultado": "ninguno"}
            lado.append((c.nombre, c.total_usd, c.total_ha_usd, c.ha_limpias, c.por_labor,
                         _en_linea(c, desglose, c.ha_limpias)))
        titulo = f"Gasto en {lado[0][0]} contra {lado[1][0]}:"
    else:
        de = "los cultivos, "
        lado = []
        for x in (anio, otro):
            e = op.gasto_establecimiento(conn, x)
            rubros = op._ordenar(op._juntar([r for c in e.campanas for r in c.por_labor]), e.ha)
            lado.append((f"Campaña {e.nombre}", e.total_usd, e.total_ha_usd, e.ha, rubros,
                         _en_linea(_sumar([*e.campanas, *e.en_preparacion]), desglose, None)))
        titulo = (f"Gasto del establecimiento, campaña {_campana_nombre(anio)} contra {_campana_nombre(otro)}:")
    return _comparacion(titulo, *lado, de), detalle


def responder(conn: psycopg.Connection, eleccion: dict, referencia: date, periodo=None) -> tuple[str, dict]:
    """`periodo`: ya resuelto (micampo.bot.consultas.Periodo), o None si no se dijo."""
    detalle = {"consulta": "gasto", "lote": eleccion.get("lote"), "campo": eleccion.get("campo"),
               "cultivo": eleccion.get("cultivo"), "campana": eleccion.get("campana"), "anio": eleccion.get("anio")}
    desglose = eleccion.get("desglose") if eleccion.get("desglose") in DESGLOSES else None
    if desglose:
        detalle["desglose"] = desglose
    if not ve_costos(conn):                                     # RB-18, HU-08
        return op.SIN_PERMISO, {**detalle, "resultado": "sin_permiso"}
    anio = _anio(eleccion, referencia)
    if anio == "error":
        return NO_ENTENDI_CAMPANA, {**detalle, "resultado": "sin_campana"}
    cultivo = _cultivo(conn, eleccion.get("cultivo"))
    if isinstance(cultivo, str):
        return cultivo, {**detalle, "resultado": "sin_cultivo"}
    lugar = None
    if eleccion.get("lote") or eleccion.get("campo"):
        lugar = consulta_lote.resolver_lugar(conn, eleccion.get("lote"), eleccion.get("campo"),
                                             falta=FALTA_LOTE_O_CAMPANA, pregunta=PREGUNTA, todo=True)
        if isinstance(lugar, str):
            return lugar, {**detalle, "resultado": "sin_lugar"}
        if lugar.todo:                                          # «el campo en general»: el establecimiento
            lugar = None
    otro = _contra(eleccion, anio if anio is not None else op.campana_actual(referencia), referencia)
    if otro == "error":
        return NO_ENTENDI_COMPARAR, {**detalle, "resultado": "sin_comparar"}
    if otro is not None:
        return _comparar(conn, lugar, cultivo, anio if anio is not None else op.campana_actual(referencia), otro,
                         desglose, detalle)
    if periodo is not None:
        return _periodo(conn, lugar, periodo, desglose, detalle)
    if lugar is not None:
        return _lugar(conn, lugar, anio, cultivo, desglose, detalle)
    if cultivo is not None:
        return _campana(conn, anio if anio is not None else op.campana_actual(referencia), cultivo, desglose,
                        detalle)
    return _establecimiento(conn, anio if anio is not None else op.campana_actual(referencia), desglose, detalle)
