"""Consulta de margen del bot: «¿cuánto me deja Las 80?», «¿y si rinde 2.500?», «¿con cuánto empato?» (mejoras de diciembre,
punto 2; RB-17, RB-18, HU-07).

El modelo solo elige el lote, el campo o el cultivo y, si se dice, el rinde para probar, tal como se dijeron. Los números
salen de micampo.operaciones.proyecciones, la misma operación del panel, con los datos del lote o, si les falta algo, con la
cuenta que el dueño hizo a mano: el bot no carga ni cambia nada.

- Siempre dice cómo se llega: lo que entra (toneladas y precio), los costos y lo que queda en US$, por ha y en % de lo que entra
  (pedido de Maxi del 28/12/2026).
- Un lote ya cosechado: con los kilos que salieron, lo vendido a su precio y lo demás al de referencia, como el panel.
- Un lote sin cosechar, o con un rinde dicho: la estimación con rinde normal, bajo y bueno, y el rinde para no perder.
- Un campo, un cultivo o ninguno: una línea por lote y el total, con los ya cerrados de la última campaña de cada grano. Con el
  ciclo abierto no se sabe si la cosecha terminó: dice cuánto lleva y lo avisa junto al total.
- Si algo se vendió con precio, la cuenta hecha a mano no sirve, porque tiene otro: dice qué dato falta, como el panel.
- Con un precio dicho («¿y si vendo a 360?»), lo que no se vendió vale eso, y lo dice (pedido de Maxi del 29/12/2026).
- El rinde se responde siempre en kg/ha. Un número chico sin unidad («si rinde 25») no se adivina: se pregunta.
- Solo quien ve todo (el dueño, o el encargado al que le habilitó los márgenes).
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

import psycopg

from micampo.bot import consulta_gasto, consulta_lote
from micampo.bot.cargas.comun import a_decimal, fmt_numero, fmt_plata
from micampo.bot.consulta_granos import toneladas
from micampo.operaciones import granos as op_granos
from micampo.operaciones import proyecciones as op
from micampo.operaciones.comun import ve_todo
from micampo.operaciones.margen import Partes

KG = {"kg": 1, "qq": 100, "t": 1000}             # kilos que tiene cada unidad en la que se dice un rinde
MINIMO_SIN_UNIDAD = 100                          # por debajo, no son kilos: serán quintales o toneladas
MAX_LINEAS = 10
MAX_NOMBRES = 4                                  # en un aviso de la lista; con más, dice cuántos lotes son

FALTA_LOTE = ("¿De qué lote? Preguntame de nuevo con el nombre del lote, por ejemplo «¿cuánto me deja el lote 3?».")
NO_ENTENDI_RINDE = ("No entendí con qué rinde. Decímelo en kilos por ha, por ejemplo «¿cuánto me deja el lote 3 si rinde "
                    "2.500 kilos?».")
NO_ENTENDI_PRECIO = ("No entendí el precio. Decímelo en dólares por tonelada, por ejemplo «¿cuánto me deja el lote 3 si vendo a 350 dólares "
                     "la tonelada?».")
PRECIO_MINIMO, PRECIO_MAXIMO = 60, 2000          # US$ por tonelada: por debajo serán quintales; por encima, pesos
DICHO = "el precio que dijiste"
DONDE = "Se carga en el panel: Más, «Cuentas de rendimiento»."
ESTIMACION = {False: "Es una estimación con los datos del lote y los valores de referencia.",
              True: "Es una estimación con la cuenta hecha a mano en el panel."}


def _falta(c: op.Calculadora, faltan: list[str] | None = None) -> str:
    """Qué dato falta para la cuenta, en palabras."""
    grano = (c.datos.alquiler_cultivo or "").lower()
    nombres = {"precio": "el precio de venta", "flete": "el flete y comisión", "rindes": "los rindes de referencia",
               "gasto_total": "el gasto total por ha", "cosecha": "la cosecha", "alquiler": "si el campo es propio o alquilado",
               "precio_alquiler": f"el precio de {grano}, con que se paga el alquiler"}
    dichos = [nombres[f] for f in (c.faltan if faltan is None else faltan)]
    return " y ".join([", ".join(dichos[:-1]), dichos[-1]] if len(dichos) > 1 else dichos)


def _kg_ha(eleccion: dict) -> Decimal | None | str:
    """El rinde dicho, en kg por ha; None si no se dijo, "error" si no se entiende."""
    if eleccion.get("rinde") is None:
        return None
    dicho, unidad = a_decimal(eleccion["rinde"]), eleccion.get("rinde_unidad")
    if dicho is None or (unidad is None and dicho < MINIMO_SIN_UNIDAD):
        return "error"
    kg = dicho * KG.get(unidad, 1)
    return kg if 0 < kg <= op.RINDE_MAXIMO else "error"


def precio_dicho(eleccion: dict) -> Decimal | None | str:
    """El precio para probar, en US$ por tonelada; None si no se dijo, "error" si no se entiende."""
    if eleccion.get("precio") is None:
        return None
    precio = a_decimal(eleccion["precio"])
    return precio if precio is not None and PRECIO_MINIMO <= precio <= PRECIO_MAXIMO else "error"


def _deja(importe: Decimal) -> str:
    return f"te deja {fmt_plata(importe, 'USD')}" if importe >= 0 else f"perdés {fmt_plata(-importe, 'USD')}"


def _kg(rinde: Decimal) -> str:
    return f"{fmt_numero(rinde)} kg/ha"


def _entero(importe: Decimal) -> Decimal:
    return importe.quantize(Decimal(1), ROUND_HALF_UP)


def _usd(importe: Decimal) -> str:
    """Los importes del lote, sin centavos."""
    return fmt_plata(_entero(importe), "USD")


def _sumar(partes: list[tuple[str, Decimal, str]], total: Decimal) -> list[str]:
    """Un renglón por parte, sin centavos. Lo que se pierde al redondear va en la más grande, para que la suma dé."""
    partes = [(que, _entero(v), detalle) for que, v, detalle in partes if _entero(v)]
    if partes:
        mayor = max(range(len(partes)), key=lambda i: partes[i][1])
        que, valor, detalle = partes[mayor]
        partes[mayor] = que, valor + total - sum(v for _, v, _ in partes), detalle
    return [f"- {que}: {fmt_plata(v, 'USD')}{detalle}" for que, v, detalle in partes]


def _de_lo_que_entra(queda: Decimal, entra: Decimal) -> str:
    return f", el {fmt_numero(_entero(abs(queda) / entra * 100))}% de lo que entra" if entra > 0 else ""


def _la_cuenta(p: Partes | op_granos.Margen, ingreso: list[str], gastos: list[tuple[str, Decimal, str]]) -> list[str]:
    """Lo que entra y lo que cuesta: la diferencia es lo que deja (pedido de Maxi del 28/12/2026)."""
    costos = _entero(p.entra) - _entero(p.queda)
    return [f"Ingreso: {_usd(p.entra)}", *ingreso, f"Costos: {fmt_plata(costos, 'USD')}",
            *_sumar([*gastos, ("Cosecha", p.cosecha, ""), ("Flete y comisión", p.flete, "")], costos)]


def _incompletas(c: op.Calculadora) -> list[str]:
    lineas = consulta_gasto._ojo(len(c.pendientes), c.pendientes, que_pasa="puede dejar menos")
    if c.incompletas > len(c.pendientes):        # las cosechas embolsadas sin tarifa
        lineas.append("Ojo: falta el valor de referencia del embolsado; puede dejar menos.")
    return lineas


def _estimado(c: op.Calculadora, lugar: consulta_lote.Lugar, rinde: Decimal | None, cosechado: bool = False,
              precio: Decimal | None = None) -> str:
    """Con un rinde: el normal, el que se dijo o, si a lo cosechado le falta algún dato, el que dio el lote."""
    e = c.estimacion
    if e is None:
        return f"Todavía no se puede hacer la cuenta {lugar.de} ({c.ciclo}): falta {_falta(c)}. {DONDE}"
    cuenta = e.cuenta
    elegido = rinde if rinde is not None else e.normal
    con = f"con {'lo cosechado, ' if cosechado else ''}{_kg(elegido)}" if rinde is not None else f"con rinde normal ({_kg(elegido)})"
    p = cuenta.partes(elegido, c.ha)
    otro = (c.alquiler_usd_ha or Decimal(0)) * c.ha if not e.a_mano else Decimal(0)      # pagado en otro grano: va en los gastos
    falta = c.guardada.falta_gastar_ha if e.a_mano else c.falta_gastar_ha
    detalle = (" (puestos a mano)" if e.a_mano and c.guardada.gastos_a_mano_ha is not None else
               f" ({_usd(c.gastado_ha * c.ha)} ya cargados y {_usd(falta * c.ha)} que faltan)" if falta else "")
    lineas = [f"{lugar.en[0].upper()}{lugar.en[1:]}, {c.ciclo}: {con} {_deja(_entero(p.queda))}. Son "
              f"{fmt_plata(abs(cuenta.por_ha(elegido)), 'USD')} por ha{_de_lo_que_entra(p.queda, p.entra)}."]
    lineas += _la_cuenta(p, [f"- {toneladas(elegido * c.ha)} a {fmt_plata(cuenta.precio_t, 'USD')} la tonelada, "
                             + (DICHO if precio is not None else "el precio que pusiste en el panel" if e.a_mano else "el precio de referencia")],
                         [("Labores e insumos", p.gastos - otro, detalle), ("Alquiler", p.alquiler + otro, "")])
    if rinde is None:
        lineas += ["Con otro rinde:", *(f"- {op.NOMBRE_RINDE[x.nombre].capitalize()} ({_kg(x.rinde)}): {_deja(x.por_ha)} por ha"
                                        for x in e.resultado.escenarios if x.nombre != "normal")]
    minimo = cuenta.para_no_perder()
    lineas.append(f"Para no perder tenés que sacar {_kg(minimo)}." if minimo is not None else
                  "Con ese precio y ese flete no hay rinde que alcance para no perder." if cuenta.precio_t <= cuenta.flete_t else
                  "Con ese alquiler no hay rinde que alcance para no perder.")
    if e.a_mano and c.cargado_despues is not None:
        lineas.append(f"Ojo: desde que se guardó se cargaron {fmt_plata(c.cargado_despues, 'USD')} por ha; fijate si lo que "
                      "falta gastar sigue igual.")
    if not (e.a_mano and c.guardada.gastos_a_mano_ha is not None):
        lineas += _incompletas(c)
    return "\n".join([*lineas, ESTIMACION[e.a_mano]])


def _sirve_a_mano(c: op.Calculadora, r: op_granos.ResultadoLote) -> bool:
    """La cuenta a mano tiene su propio precio: si algo ya se vendió con el suyo, daría un margen que no es."""
    return bool(c.a_mano and r.rinde and r.precio_promedio_t is None)


def _cosechado(c: op.Calculadora, r: op_granos.ResultadoLote, lugar: consulta_lote.Lugar, precio: Decimal | None = None) -> str:
    """Con lo que salió del lote: lo vendido, a su precio; lo demás, al de referencia."""
    m = r.margen
    if m is None:                                # falta algún dato: la cuenta a mano, con el rinde que dio
        return (_estimado(c, lugar, r.rinde, cosechado=True, precio=precio) if _sirve_a_mano(c, r) else
                f"Todavía no se puede hacer la cuenta {lugar.de} ({c.ciclo}), que lleva {toneladas(r.kg)} cosechadas: falta "
                f"{_falta(c, r.faltan)}. {DONDE}")
    lineas = [f"{lugar.en[0].upper()}{lugar.en[1:]}, {c.ciclo}: con lo cosechado ({toneladas(r.kg)}, {_kg(r.rinde)}) "
              f"{_deja(_entero(m.queda))}. Son {fmt_plata(abs(r.margen_ha), 'USD')} por ha{_de_lo_que_entra(m.queda, m.entra)}."]
    vendido = r.vendido - r.vendido_sin_precio
    por_vendido = vendido * (r.precio_promedio_t or 0) / 1000
    resto = max(r.guardado, Decimal(0)) + r.vendido_sin_precio + r.alquiler
    ingreso = _sumar([
        (f"Vendido, {toneladas(vendido)} a {fmt_plata(r.precio_promedio_t or 0, 'USD')} la tonelada", por_vendido, ""),
        (f"{'Lo demás' if vendido else 'Sin vender'}, {toneladas(resto)} a {fmt_plata(r.precio_referencia_t or 0, 'USD')}, "
         + (DICHO if precio is not None else "el precio de referencia"), m.entra - por_vendido, "")], _entero(m.entra))
    lineas += _la_cuenta(m, ingreso, [("Labores e insumos", m.gastos - c.embolsado_usd, ""), ("Embolsado", c.embolsado_usd, ""),
                                       ("Alquiler", m.alquiler, "")])
    minimo = _para_no_perder(c, r)
    if minimo is not None:
        lineas.append(f"Para no perder había que sacar {_kg(minimo)}.")
    lineas += _incompletas(c)
    if c.cerrado is None:
        lineas.append("Todavía puede cambiar: si falta cosechar o cargar algún gasto, o cuando se venda lo que queda.")
    elif resto > r.alquiler:
        lineas.append("Todavía puede cambiar, cuando se venda lo que queda.")
    return "\n".join(lineas)


def _para_no_perder(c: op.Calculadora, r: op_granos.ResultadoLote) -> Decimal | None:
    """El rinde con el que lo cosechado hubiera quedado en cero, a los precios de esa cuenta."""
    m = r.margen
    en_pct = c.datos.modo == "alquilado_pct"     # se lleva una parte de cada kilo; los otros alquileres son fijos
    por_kg = Fraction(m.entra - m.flete - (m.alquiler if en_pct else 0)) / Fraction(r.kg)
    if por_kg <= 0 or not c.ha:
        return None
    kg_ha = Fraction(m.gastos + m.cosecha + (0 if en_pct else m.alquiler)) / por_kg / Fraction(c.ha)
    return Decimal(-(-kg_ha.numerator // kg_ha.denominator))


@dataclass(frozen=True)
class _DelLote:
    """Lo que va en la lista de varios: con lo cosechado o, si no hay, con el rinde de la estimación."""
    c: op.Calculadora
    r: op_granos.ResultadoLote | None = None     # lo cosechado
    entra: Decimal | None = None                 # None: faltan datos
    queda: Decimal | None = None
    por_ha: Decimal | None = None
    incompleto: bool = False                     # usa los gastos cargados y a alguno le falta el costo

    @property
    def cosechado(self) -> bool:
        return self.r is not None

    @property
    def a_medias(self) -> bool:
        """Con el ciclo abierto puede faltar cosechar."""
        return self.cosechado and self.c.cerrado is None


def _del_lote(c: op.Calculadora, r: op_granos.ResultadoLote | None, rinde: Decimal | None) -> _DelLote:
    if r is not None and r.margen is not None:
        return _DelLote(c, r, r.margen.entra, r.margen.queda, r.margen_ha, c.incompletas > 0)
    e = c.estimacion if r is None else c.a_mano if _sirve_a_mano(c, r) else None
    if e is None:
        return _DelLote(c, r)
    elegido = r.rinde if r is not None else rinde if rinde is not None else e.normal
    p = e.cuenta.partes(elegido, c.ha)
    return _DelLote(c, r, p.entra, p.queda, e.cuenta.por_ha(elegido),
                    c.incompletas > 0 and not (e.a_mano and c.guardada.gastos_a_mano_ha is not None))


def _entra_y_cuesta(entra: Decimal, queda: Decimal) -> str:
    return f"entran {_usd(entra)} y cuesta {fmt_plata(_entero(entra) - _entero(queda), 'USD')}"


def _linea(d: _DelLote) -> str:
    c = d.c
    quien = f"- {c.lote}, {c.ciclo}" + (f", lleva {toneladas(d.r.kg)}" if d.a_medias else ", cosechado" if d.cosechado else "")
    if d.queda is None:
        return f"{quien}: faltan datos" + (f" ({_falta(c, d.r.faltan)})" if d.cosechado else "")
    e = c.estimacion
    minimo = e.cuenta.para_no_perder() if e and not d.cosechado else None
    return (f"{quien}: {_deja(_entero(d.queda)).removeprefix('te deja ')} "
            f"({fmt_plata(abs(d.por_ha), 'USD')} por ha), {_entra_y_cuesta(d.entra, d.queda)}"
            + (f"; para no perder, {_kg(minimo)}" if minimo is not None else "")
            + (", a mano" if e and e.a_mano and not d.cosechado else ""))


def _cuales(lotes: list[_DelLote]) -> str:
    """«Molino y Las 80»; si son muchos, cuántos."""
    nombres = [d.c.lote for d in lotes]
    if len(nombres) > MAX_NOMBRES:
        return f"{len(nombres)} lotes"
    return " y ".join([", ".join(nombres[:-1]), nombres[-1]] if len(nombres) > 1 else nombres)


def _aviso(con_cuenta: list[_DelLote]) -> str:
    """Lo que puede cambiar la cuenta de varios, junto al total y en un solo renglón (29/12/2026: eran tres avisos seguidos)."""
    cuenta = "el total" if len(con_cuenta) > 1 else "la cuenta"
    partes = []
    if a_medias := [d for d in con_cuenta if d.a_medias]:
        partes.append(f"{cuenta} toma solo lo cosechado hasta ahora en {_cuales(a_medias)}, con todos los gastos (si falta "
                      "cosechar, va a cambiar)")
    if incompletos := [d for d in con_cuenta if d.incompleto]:
        partes.append(f"hay costos incompletos en {_cuales(incompletos)} (puede dejar menos)")
    return f"Ojo, es una estimación: {', y '.join(partes)}." if partes else "Es una estimación."


def _varios(lotes: list[_DelLote], rinde: Decimal | None, precio: Decimal | None = None) -> str:
    con_cuenta = [d for d in lotes if d.queda is not None]
    if not con_cuenta:
        return f"Todavía no se puede hacer la cuenta de ningún lote: faltan datos. {DONDE}"
    con = f"con {_kg(rinde)}" if rinde is not None else "con rinde normal"
    if any(d.cosechado for d in con_cuenta):
        con = "con lo cosechado" + ("" if all(d.cosechado for d in con_cuenta) else f" o, si no se cosechó, {con}")
    if precio is not None:
        con += f" y lo que falta vender a {fmt_plata(precio, 'USD')} la tonelada"
    lineas = [f"Cuánto deja cada lote, {con}:", *(_linea(d) for d in lotes[:MAX_LINEAS])]
    if len(lotes) > MAX_LINEAS:
        lineas.append(f"Y {len(lotes) - MAX_LINEAS} más en el panel.")
    if len(con_cuenta) > 1:
        entra, queda = sum(d.entra for d in con_cuenta), sum(d.queda for d in con_cuenta)
        lineas.append(f"Total: {_deja(_entero(queda)).removeprefix('te deja ')}{_de_lo_que_entra(queda, entra)}. En {len(con_cuenta)} "
                      f"lotes {_entra_y_cuesta(entra, queda)}.")
    lineas.append(_aviso(con_cuenta))
    if len(con_cuenta) < len(lotes):
        lineas.append(f"Los que faltan: {DONDE[0].lower()}{DONDE[1:]}")
    return "\n".join(lineas)


def responder(conn: psycopg.Connection, eleccion: dict) -> tuple[str, dict]:
    detalle = {"consulta": "margen", **{k: eleccion.get(k) for k in ("lote", "campo", "cultivo", "rinde", "rinde_unidad", "precio")}}
    if not ve_todo(conn):                                       # RB-18
        return op.SIN_PERMISO, {**detalle, "resultado": "sin_permiso"}
    rinde = _kg_ha(eleccion)
    if rinde == "error":
        return NO_ENTENDI_RINDE, {**detalle, "resultado": "sin_rinde"}
    cultivo = consulta_gasto._cultivo(conn, eleccion.get("cultivo"))
    if isinstance(cultivo, str):
        return cultivo, {**detalle, "resultado": "sin_cultivo"}
    lugar = None
    if eleccion.get("lote") or eleccion.get("campo"):
        lugar = consulta_lote.resolver_lugar(conn, eleccion.get("lote"), eleccion.get("campo"), falta=FALTA_LOTE,
                                             pregunta="¿cuánto me deja", todo=True)
        if isinstance(lugar, str):
            return lugar, {**detalle, "resultado": "sin_lugar"}
    precio = precio_dicho(eleccion)
    if precio == "error":
        return NO_ENTENDI_PRECIO, {**detalle, "resultado": "sin_precio"}
    e = op_granos.existencias(conn) if rinde is None else None  # con un rinde dicho se prueba ese, aunque ya se haya cosechado

    def resultado(c: op.Calculadora) -> op_granos.ResultadoLote | None:
        return None if e is None else op_granos.resultado_ciclo(conn, c.ciclo_id, e, precio_t=precio)

    if lugar is not None and not lugar.es_campo:
        c = _del_ciclo(conn, lugar.lote_ids[0], cultivo and cultivo[0], e)
        if c is None:
            return (f"{lugar.en[0].upper()}{lugar.en[1:]} todavía no tiene cultivo: la cuenta se puede hacer después de cargar la "
                    "siembra."), {**detalle, "resultado": "sin_ciclo"}
        c, r = c if precio is None else c.con_precio(precio), resultado(c)
        d = _del_lote(c, r, rinde)
        return (_cosechado(c, r, lugar, precio) if r else _estimado(c, lugar, rinde, precio=precio)), {
            **detalle, "resultado": "uno", "lote_id": str(c.lote_id), "cosechado": r is not None,
            "por_ha": None if d.por_ha is None else str(d.por_ha)}
    lotes = op.calculadoras(conn).lotes
    if e is not None:
        lotes = [*lotes, *_cerrados(conn, e, lotes)]
    lotes = [c for c in lotes if (cultivo is None or c.cultivo_id == cultivo[0]) and (lugar is None or c.lote_id in lugar.lote_ids)]
    if not lotes:
        que = f" con {cultivo[1].lower()}" if cultivo else " con un cultivo"
        return f"No hay lotes{que} en curso.", {**detalle, "resultado": "sin_lotes"}
    if precio is not None:
        lotes = [c.con_precio(precio) for c in lotes]
        if len({c.cultivo_id for c in lotes}) > 1:
            return "¿De qué grano es ese precio? Preguntame de nuevo con el grano, por ejemplo «¿cuánto me deja la soja si vendo a 300?».", {
                **detalle, "resultado": "sin_cultivo"}
    return _varios([_del_lote(c, resultado(c), rinde) for c in lotes], rinde, precio), {
        **detalle, "resultado": "varios", "lotes": [str(c.lote_id) for c in lotes]}


def _cerrados(conn: psycopg.Connection, e: op_granos.Existencias, abiertos: list[op.Calculadora]) -> list[op.Calculadora]:
    """Los ciclos cerrados con cosecha, de la última campaña de cada grano, aunque les falten datos para la cuenta."""
    cerrados = [c for c in op.calculadoras_de_ciclos(conn, [i for i, x in e.ciclos.items() if i and x.cosechado]) if c.cerrado]
    ultima: dict = {}
    for c in [*abiertos, *cerrados]:
        ultima[c.cultivo_id] = max(c.campana_anio, ultima.get(c.cultivo_id, c.campana_anio))
    return sorted((c for c in cerrados if c.campana_anio == ultima[c.cultivo_id]), key=lambda c: (c.cultivo, c.campo, c.lote))


def _del_ciclo(conn: psycopg.Connection, lote_id, cultivo_id, e: op_granos.Existencias | None) -> op.Calculadora | None:
    """La del ciclo en curso. Si no tiene cultivo, o se preguntó por otro grano, la del último que se cosechó en ese lote."""
    c = op.calculadora(conn, lote_id)
    if e is None or c is not None and cultivo_id in (None, c.cultivo_id):
        return c
    ultimos = op_granos.ultimos_cosechados(conn, [lote_id], cultivo_id)
    return op.calculadora_del_ciclo(conn, ultimos[0].ciclo_id) if ultimos else c
