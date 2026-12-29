"""Consultas de listas y de quién cargó (RB-17, RB-18, RF-38; pedido del 15/12/2026, logs del bot):

- lotes: «pasame la lista de lotes en preparación», «¿qué lotes tengo con soja?». Sale de listar_campos, la misma
  operación de GET /api/campos: cada lote con el cultivo o el estado de su ciclo y sus ha.
- productos: «mandame los productos que tengo», «¿qué herbicidas tengo?». Sale de listar_productos (GET
  /api/productos), con el stock y sin precios: la ven el dueño y el encargado.
- quien_cargo: «¿quién cargó la pulverización de hoy del lote frente?». Sale de operaciones.autoria; solo el dueño
  (RF-38).
- silobolsas: «¿qué silobolsas tengo?», «¿cuánto girasol tengo guardado?». Sale de listar_silobolsas (GET
  /api/silobolsas): las toneladas y dónde está cada una, y lo que hay en los acopios, de qué lotes es y, para quien ve
  todo, cuánta plata es (pedido de Maxi del 29/12/2026). La ven el dueño y el encargado (RF-43).

El modelo elige la consulta y sus filtros; la lista la arma el sistema.
"""
import re
from datetime import date, timedelta

import psycopg

from micampo.bot import consulta_granos, consulta_lote, consulta_margen
from micampo.bot.cargas.comun import fmt_numero
from micampo.bot.cargas.granos import _buscar_bolsa
from micampo.bot.cargas.labor import Labor as CargaLabor
from micampo.bot.cargas.silobolsa import buscar_grano
from micampo.bot.textos import normalizar
from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion, SinPermiso
from micampo.operaciones.autoria import quien_cargo
from micampo.operaciones.campos import listar_campos
from micampo.operaciones.comun import ve_todo
from micampo.operaciones.granos import listar_granos, nombre_del_grano
from micampo.operaciones.productos import listar_productos
from micampo.operaciones.silobolsas import con_rotulo, listar_silobolsas

ESTADOS = ("en_preparacion", "abierto", "sin_ciclo")
TIPOS_CARGA = ("labor", "lluvia", "compra", "gasoil", "silobolsa", "grano", "uso")   # sin desmonte por ahora (21/12/2026)
MAX_LOTES = 25
MAX_PRODUCTOS = 20
MAX_SILOBOLSAS = 10
MAX_CARGAS = 3
# Lo que se dice sin nombrar una silobolsa ni un acopio en particular.
_SIN_NOMBRE = {"silobolsa", "silobolsas", "bolsa", "bolsas", "bolson", "bolsones", "silo", "silos", "acopio", "acopios", "grano", "granos",
               "guardado", "guardada", "todo", "toda", "todos", "todas", "el", "la", "los", "las", "de", "del", "en", "mi", "mis", "y"}
PRECIO_DE_QUE_GRANO = "¿De qué grano es ese precio? Preguntame de nuevo con el grano, por ejemplo «si vendo la soja a 300, ¿cuánto me entra?»."
DIAS_QUIEN = 60                  # sin período, lo cargado en los últimos dos meses

_ESTADO_TITULO = {"en_preparacion": "en preparación", "abierto": "sembrados (ciclo en curso)",
                  "sin_ciclo": "sin ciclo (libres)"}
_CATEGORIAS = {"herbicida": "herbicidas", "insecticida": "insecticidas", "fungicida": "fungicidas",
               "coadyuvante": "coadyuvantes", "fertilizante": "fertilizantes", "semilla": "semillas",
               "silobolsa": "silobolsas", "repuesto": "repuestos", "otro": "otros"}
_UNIDADES = {"l": "l", "kg": "kg", "bolsa": "bolsas", "unidad": "unidades", "m": "m"}
_ORIGEN = {"bot": "por WhatsApp", "panel": "desde el panel", "administrador": "como administrador"}


def _estado_lote(lote) -> str:
    ciclo = lote.ciclo
    if ciclo is None:
        return "sin ciclo"
    if ciclo.estado == "en_preparacion":
        return f"{ciclo.cultivo}, en preparación" if ciclo.cultivo else "en preparación"
    return f"{ciclo.nombre}, en curso"


def lotes(conn: psycopg.Connection, eleccion: dict) -> tuple[str, dict]:
    estado = eleccion.get("estado_ciclo") if eleccion.get("estado_ciclo") in ESTADOS else None
    cultivo = normalizar(eleccion["cultivo"]) if isinstance(eleccion.get("cultivo"), str) and \
        eleccion["cultivo"].strip() else None
    detalle = {"consulta": "lotes", "estado_ciclo": estado, "cultivo": eleccion.get("cultivo"),
               "campo": eleccion.get("campo")}
    campos = listar_campos(conn)
    if eleccion.get("campo"):
        lugar = consulta_lote.resolver_lugar(conn, None, eleccion["campo"], todo=True)
        if isinstance(lugar, str):
            return lugar, {**detalle, "resultado": "sin_lugar"}
        ids = set(lugar.lote_ids)
    else:
        ids = None
    pares = [(l, c.nombre) for c in campos for l in c.lotes]
    elegidos = []
    for lote, campo in pares:
        ciclo = lote.ciclo
        if ids is not None and lote.id not in ids:
            continue
        if estado == "sin_ciclo" and ciclo is not None or estado and estado != "sin_ciclo" and (
                ciclo is None or ciclo.estado != estado):
            continue
        if cultivo and (ciclo is None or not ciclo.cultivo or normalizar(ciclo.cultivo) not in cultivo.split()
                        and normalizar(ciclo.cultivo) != cultivo):
            continue
        elegidos.append((lote, campo))
    que = " ".join(x for x in (
        f"con {eleccion['cultivo'].strip().capitalize()}" if cultivo else None,
        _ESTADO_TITULO[estado] if estado else None) if x)
    titulo = f"Lotes {que}" if que else "Tus lotes"
    detalle["lote_ids"] = [str(l.id) for l, _ in elegidos]
    if not elegidos:
        return f"No hay lotes {que or 'cargados'}.", {**detalle, "resultado": "ninguno"}
    ha = sum((l.ciclo.ha_limpias if l.ciclo else l.ha_limpias for l, _ in elegidos), start=0)
    lineas = [f"{titulo}: {len(elegidos)}, {fmt_numero(ha)} ha."]
    lineas += [f"- {CargaLabor._nombre_lote(l.nombre, c, pares)}: {_estado_lote(l)}, "
               f"{fmt_numero(l.ciclo.ha_limpias if l.ciclo else l.ha_limpias)} ha" for l, c in elegidos[:MAX_LOTES]]
    if len(elegidos) > MAX_LOTES:
        lineas.append(f"Y {len(elegidos) - MAX_LOTES} más en el panel.")
    return "\n".join(lineas), {**detalle, "resultado": "lista"}


def productos(conn: psycopg.Connection, eleccion: dict) -> tuple[str, dict]:
    dicho = " ".join(eleccion["producto"].split()) if isinstance(eleccion.get("producto"), str) else ""
    detalle = {"consulta": "productos", "producto": dicho or None}
    todos = [(e, s) for e, s in listar_productos(conn) if e.producto_id is not None and e.categoria != "repuesto"]
    filtro = normalizar(dicho)
    categoria = next((k for k, v in _CATEGORIAS.items() if filtro in (k, v, normalizar(v))), None)
    if categoria:
        todos = [(e, s) for e, s in todos if e.categoria == categoria]
    elif filtro:
        todos = [(e, s) for e, s in todos if filtro in normalizar(e.nombre)]
    todos.sort(key=lambda x: normalizar(x[0].nombre))
    que = _CATEGORIAS.get(categoria) if categoria else (f"productos con «{dicho}»" if filtro else "productos")
    if not todos:
        return f"No tenés {que} cargados.", {**detalle, "resultado": "ninguno"}
    lineas = [f"Tus {que}: {len(todos)}."]
    for e, s in todos[:MAX_PRODUCTOS]:
        unidad = _UNIDADES.get(e.unidad, e.unidad)
        lineas.append(f"- {e.nombre}: {fmt_numero(s, 3)} {unidad}" + (" (en negativo, revisalo)" if s < 0 else ""))
    if len(todos) > MAX_PRODUCTOS:
        lineas.append(f"Y {len(todos) - MAX_PRODUCTOS} más en el panel.")
    return "\n".join(lineas), {**detalle, "resultado": "lista", "productos": len(todos)}


def silobolsas(conn: psycopg.Connection, eleccion: dict) -> tuple[str, dict]:
    dicho = " ".join(eleccion["cultivo"].split()) if isinstance(eleccion.get("cultivo"), str) else ""
    detalle = {"consulta": "silobolsas", "cultivo": dicho or None}
    grano = buscar_grano(conn, dicho) if dicho else None
    if dicho and grano is None:
        return f"No conozco el grano «{dicho}».", {**detalle, "resultado": "sin_grano"}
    precio = consulta_margen.precio_dicho(eleccion)
    if precio == "error":
        return consulta_margen.NO_ENTENDI_PRECIO, {**detalle, "resultado": "sin_precio"}
    granos = listar_granos(conn, grano.id if grano else None)
    lugar = eleccion.get("producto") if _nombra_un_lugar(conn, eleccion.get("producto")) else None
    acopio = consulta_granos.acopio_nombrado(conn, lugar)
    todas, nombrada, aviso = listar_silobolsas(conn, grano.id if grano else None), None, []
    if lugar and not acopio:
        dichas = _buscar_bolsa(lugar, [s.nombre for s in todas])
        if len(dichas) == 1:
            todas = [nombrada := todas[dichas[0]]]
        else:
            aviso = [f"Hay más de una silobolsa que puede ser «{lugar}»." if dichas else
                     f"No encontré {grano.nombre.lower() if grano else 'grano'} guardado en «{lugar}»."]
    lo_guardado = [a for a in granos.acopios if a.acopio == acopio] if acopio else [nombrada] if nombrada else granos.totales
    if precio is not None and ve_todo(conn) and len({x.cultivo_id for x in lo_guardado if x.kg > 0}) > 1:
        return PRECIO_DE_QUE_GRANO, {**detalle, "resultado": "sin_cultivo"}
    vale = consulta_granos.cuanto_vale(conn, lo_guardado, precio)
    if acopio:
        return "\n".join([consulta_granos.lo_del_acopio(conn, acopio, grano.id if grano else None), *vale]), {
            **detalle, "acopio": acopio, "resultado": "acopio"}
    detalle["ids"] = [str(s.id) for s in todas[:MAX_SILOBOLSAS]]
    # Las vacías que se compraron son stock de insumos, no silobolsas con grano: se dicen aparte.
    vacias = [] if grano else [f"- {e.nombre}: {fmt_numero(s, 3)} {_UNIDADES['unidad']}"
                               for e, s in listar_productos(conn) if e.categoria == "silobolsa" and s]
    sin_usar = "\n".join(["Sin usar, en el stock de insumos:", *vacias]) if vacias else ""
    aparte = vale if nombrada else consulta_granos.en_acopios(conn, grano.id if grano else None) + ([sin_usar] if sin_usar else []) + vale
    if not todas:
        texto = f"No tenés {grano.nombre.lower()} en silobolsas." if grano else "No tenés silobolsas cargadas."
        return "\n".join([*aviso, texto, *aparte]), {**detalle, "resultado": "ninguna"}
    pares = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]
    nombres = {l.id: CargaLabor._nombre_lote(l.nombre, c, pares) for l, c in pares}
    total = f"{fmt_numero(sum(s.kg for s in todas) / 1000, 3)} t"
    n = len(todas)
    varias = granos.varias_campanas              # entonces no se suma todo junto y cada una dice la suya
    if varias:
        total = ", ".join(f"{fmt_numero(t.en_silobolsas / 1000, 3)} t de {nombre_del_grano(t.cultivo.lower(), t.anio)}"
                          for t in granos.totales if t.silobolsas)
    campanas = {s.id: " y ".join(nombre_del_grano(s.cultivo.lower(), c.anio) for c in s.campanas) for s in granos.silobolsas}
    lineas = [f"{grano.nombre} en silobolsas: {total} en {n}:" if grano
              else f"Tenés {n} silobolsa{'s' if n > 1 else ''} ({total}):"]
    de_lotes = {s.id: s.lotes for s in granos.silobolsas}
    lineas = [] if nombrada else aviso + lineas
    for s in todas[:MAX_SILOBOLSAS]:
        que = f"{fmt_numero(s.kg / 1000, 3)} t"
        if varias:
            que += f" de {campanas.get(s.id) or s.cultivo.lower()}"
        elif not grano or nombrada:
            que += f" de {s.cultivo.lower()}"
        donde = f"en {nombres.get(s.lote_id, s.lote)}" if s.lote_id else "en la casa"
        lineas.append(f"{'' if nombrada else '- '}{con_rotulo(s.nombre)}: {que}, {donde}")
        suyos = de_lotes.get(s.id, [])
        if nombrada:
            lineas += ["Es de:", *(f"- {_lote_de(x, nombres)}: {fmt_numero(x.kg / 1000, 3)} t" for x in suyos)]
        elif len(suyos) > 1:                     # se mezcló grano de varios lotes
            lineas[-1] += " (de " + ", ".join(f"{_lote_de(x, nombres)} {fmt_numero(x.kg / 1000, 3)} t" for x in suyos) + ")"
    if n > MAX_SILOBOLSAS:
        lineas.append(f"Y {n - MAX_SILOBOLSAS} más en el panel.")
    lineas += aparte
    return "\n".join(lineas), {**detalle, "resultado": "lista", "silobolsas": n}


def _lote_de(x, nombres: dict) -> str:
    return nombres.get(x.lote_id, x.lote) if x.lote_id else "sin saber de qué lote"


def _nombra_un_lugar(conn: psycopg.Connection, dicho) -> bool:
    """Si nombra una silobolsa o un acopio («la Casa-01»), y no solo el grano o «las silobolsas»."""
    palabras = set(re.findall(r"\w+", normalizar(dicho))) if isinstance(dicho, str) else set()
    return bool(palabras - _SIN_NOMBRE) and buscar_grano(conn, dicho) is None


def _fecha(d: date) -> str:
    return f"{d.day}/{d.month}/{d.year}"


def quien(conn: psycopg.Connection, eleccion: dict, referencia: date, periodo) -> tuple[str, dict]:
    """`periodo`: ya resuelto (micampo.bot.consultas.Periodo) o None."""
    tipo = eleccion.get("tipo_carga") if eleccion.get("tipo_carga") in TIPOS_CARGA else None
    tipo_labor = eleccion.get("tipo_labor") if eleccion.get("tipo_labor") in consulta_lote.TIPOS else None
    if tipo_labor and tipo is None:
        tipo = "labor"
    detalle = {"consulta": "quien_cargo", "tipo_carga": tipo, "tipo_labor": tipo_labor,
               "lote": eleccion.get("lote"), "campo": eleccion.get("campo")}
    lote_ids, donde = None, ""
    if eleccion.get("lote") or eleccion.get("campo"):
        lugar = consulta_lote.resolver_lugar(conn, eleccion.get("lote"), eleccion.get("campo"), todo=True,
                                             pregunta="¿quién cargó lo de")
        if isinstance(lugar, str):
            return lugar, {**detalle, "resultado": "sin_lugar"}
        if not lugar.todo:
            lote_ids, donde = lugar.lote_ids, f" en {lugar.en}"
    desde, hasta = (periodo.desde, periodo.hasta) if periodo else (referencia - timedelta(days=DIAS_QUIEN - 1),
                                                                   referencia)
    try:
        cargas = quien_cargo(conn, desde, hasta, tipo=tipo, lote_ids=lote_ids, tipo_labor=tipo_labor,
                             producto=eleccion.get("producto"))
    except SinPermiso as e:
        return str(e), {**detalle, "resultado": "sin_permiso"}
    except ErrorValidacion:
        return consulta_lote.NO_ENTENDI_LABOR, {**detalle, "resultado": "sin_labor"}
    detalle["ids"] = [str(a.id) for a in cargas[:MAX_CARGAS]]
    cuando = f" {periodo.nombre}" if periodo else f" en los últimos {DIAS_QUIEN} días"
    if not cargas:
        return f"No encontré cargas así{donde}{cuando}.", {**detalle, "resultado": "ninguna"}
    pares = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]
    nombres = {l.id: CargaLabor._nombre_lote(l.nombre, c, pares) for l, c in pares}

    def linea(a) -> str:
        nombre = nombres.get(a.lote_id, a.lote)
        lugar = (f" en {'el ' if normalizar(nombre).startswith('lote') else ''}{nombre}" if a.lote_id else "")
        hora = a.creado_en.astimezone(ZONA)
        persona = a.quien or "alguien que ya no está en el establecimiento"
        pronombre = "lo" if a.que.startswith(("Desmonte", "Gasoil", "Uso", "Envío", "Alquiler")) else "la"
        return (f"{a.que} del {_fecha(a.fecha)}{lugar}: {pronombre} cargó {persona} "
                f"{_ORIGEN.get(a.origen, '')}".rstrip()
                + f", el {hora.day}/{hora.month} a las {hora:%H:%M}.")

    if len(cargas) == 1:
        return linea(cargas[0]), {**detalle, "resultado": "una"}
    lineas = [f"Encontré {len(cargas)} cargas{donde}{cuando}; las últimas:"]
    lineas += [f"- {linea(a)}" for a in cargas[:MAX_CARGAS]]
    return "\n".join(lineas), {**detalle, "resultado": "varias"}
