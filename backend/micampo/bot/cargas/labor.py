"""Labores por el bot (HU-01, HU-02, HU-20; RF-08 a RF-10, RF-27; RN-02, RN-11, RN-13, RN-17, RN-34;
RB-06 a RB-09, RB-18, RB-23, RB-25, RB-26, RB-29).

Las reglas son las del panel: el borrador se pasa a `preparar_labor` y se prueba con `revisar_labor`, que carga la
labor en un punto de guardado y la deshace. Lo que la base rechaza vuelve con su mensaje y su marca fija, y se
convierte en la pregunta que corresponde:

- ha de más (RN-34): se preguntan las ha.
- ciclo cerrado (RB-23, HU-20): se avisa que solo el dueño lo reabre y se pregunta la fecha.
- pulverización con un equipo que no es propio (RN-11): "¿fue contratada?". Si es que no, no se puede cargar así.
- siembra con otro cultivo abierto en el lote (RN-02): "¿terminaste de cosechar?". Con el sí, se cierra el lote en
  la fecha de la siembra y se carga la siembra, en la misma transacción.

El lote, el cultivo y los productos se dicen por nombre y se buscan con reglas fijas, solo en el establecimiento (y
en el catálogo, los productos). Si hay varios posibles, se manda la lista numerada y se responde con el número
(RB-26); la elección queda en el borrador y se ve en la confirmación. Un producto del catálogo se agrega al
establecimiento al cargar (RB-19). Uno que no está en ningún lado se crea en la misma carga (RB-28, HU-13): la
categoría y la unidad salen de lo dicho (si no, se preguntan con una lista), la semilla toma el cultivo de la siembra y
el peso por bolsa más común de ese cultivo en el catálogo (sin preguntarlo), y queda sin precio, pendiente para
el dueño (RN-30). Si hay parecidos pero ninguno exacto, la lista suma "Ninguno, crearlo nuevo".

Datos del borrador (números como texto, ids como texto):
    {"lote_dicho", "campo_dicho", "lote_id", "lote_nombre", "lote_ha", "opciones_lote": [{"id", "nombre"}] | None,
     "tipo": "siembra" | "pulverizacion" | ..., "equipo": "mosquito" | "dron" | "avion" | None, "tipo_nombre",
     "fecha", "fecha_dicha", "ha", "todo_el_lote": bool, "cultivo_dicho", "cultivo_id", "cultivo_nombre",
     "contratado": bool | None (None: no se dijo), "personal_propio": bool | None, "descripcion",
     "costo": {"importe", "por": "ha" | "total", "moneda"} | None,
     "temporales": {"personas", "dias", "pago_dia", "moneda"} | None,
     "insumos": [{"producto_dicho", "dosis_ha", "cantidad", "unidad", "producto_id", "catalogo_id", "nombre",
                  "unidad_producto", "cultivo_id", "precio_usd", "categoria", "kg_por_bolsa",
                  "opciones": [...] | None, "ofrecer_nuevo": bool,
                  "nuevo": {"nombre", "categoria", "unidad", "cultivo_id", "kg_por_bolsa", "kg_tipico"} | None}],
     "cerrar_lote": bool | None}
"""
import copy
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas.comun import a_decimal, a_texto, elegido, fmt_numero, fmt_plata, numero_suelto, si_o_no
from micampo.bot.textos import normalizar
from micampo.fechas import formatear_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import labores as op
from micampo.operaciones.campos import listar_campos, obtener_lote
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.productos import RESULTADOS, buscar_productos, crear_producto
from micampo.operaciones.valores import listar_cultivos

TIPOS = ("siembra", "pulverizacion", "fertilizacion", "carpidor", "disco", "rastra_cadena", "rolo_picador",
         "carpida", "otra")
EQUIPOS = ("mosquito", "dron", "avion")
UNIDADES_DICHAS = ("l", "cc", "kg", "g", "bolsa", "semilla")
_CONVERSION = {"cc": ("l", Decimal("0.001")), "g": ("kg", Decimal("0.001"))}
MAX_LOTES_EN_LISTA = 10
# RB-28: categorías de un producto nuevo en una labor (los repuestos no son insumos, RN-36).
CATEGORIAS_NUEVO = ("herbicida", "insecticida", "fungicida", "coadyuvante", "fertilizante", "semilla", "otro")
UNIDADES_NUEVO = (("l", "Litros"), ("kg", "Kilos"))
NINGUNO = "Ninguno, crearlo nuevo"
_UNIDAD = {"l": "l", "kg": "kg", "bolsa": "bolsas", "unidad": "unidades", "semilla": "semillas"}
_POR = {"l": "litro", "kg": "kilo", "bolsa": "bolsa", "unidad": "unidad"}
# "todo", "todo el lote", "el lote entero" como respuesta a las ha: las ha limpias del lote.
_TODO_EL_LOTE = re.compile(
    r"(?:(?:fue|fueron|se hizo|se hicieron|en)\s+)?(?:todo|toda|todas|todos|completo|entero)"
    r"(?:\s+(?:el|la)\s+(?:lote|potrero))?(?:\s+(?:entero|completo))?"
    r"|(?:el\s+)?(?:lote|potrero)\s+(?:entero|completo)")
_HA = r"\b(?:ha|has|hectareas?|hectarea|son|fueron|de|en)\b"


def _moneda(valor) -> str | None:
    return valor if valor in ("ARS", "USD") else None


def _bool(valor) -> bool | None:
    return valor if isinstance(valor, bool) else None


def _uuid(valor) -> UUID | None:
    return UUID(valor) if valor else None


def _norm_lote(texto: str) -> str:
    t = normalizar(texto)
    t = re.sub(r"^(?:el |la )?(?:lote|lt|potrero)\b\s*(?:n|nro|numero|no)?\s*", "", t)
    return t.strip()


def _norm_campo(texto: str) -> str:
    return re.sub(r"^(?:el |la |los |las )?(?:campo|estancia)\b\s*", "", normalizar(texto)).strip()


def _insumo(e: dict) -> dict:
    return {"producto_dicho": e.get("producto"), "dosis_ha": a_texto(e.get("dosis_ha")),
            "cantidad": a_texto(e.get("cantidad")),
            "unidad": e.get("unidad") if e.get("unidad") in UNIDADES_DICHAS else None,
            "categoria": e.get("categoria") if e.get("categoria") in CATEGORIAS_NUEVO else None,
            "kg_por_bolsa": a_texto(e.get("kg_por_bolsa")),
            "producto_id": None, "catalogo_id": None, "nombre": None, "unidad_producto": None, "cultivo_id": None,
            "precio_usd": None, "opciones": None, "ofrecer_nuevo": False, "nuevo": None}


def _unidad_nuevo(categoria: str | None, unidad_dicha: str | None) -> str | None:
    """RB-28: la unidad del producto nuevo sale de lo dicho (litros o cc, kilos o gramos); la semilla, en bolsas."""
    if categoria == "semilla":
        return "bolsa"
    return {"l": "l", "cc": "l", "kg": "kg", "g": "kg"}.get(unidad_dicha)


def _costo(e) -> dict | None:
    if not isinstance(e, dict) or a_texto(e.get("importe")) is None:
        return None
    return {"importe": a_texto(e["importe"]), "por": e.get("por") if e.get("por") in ("ha", "total") else "total",
            "moneda": _moneda(e.get("moneda"))}


def _temporales(e) -> dict | None:
    if not isinstance(e, dict) or all(e.get(k) is None for k in ("personas", "dias", "pago_dia")):
        return None
    personas = a_decimal(e.get("personas"))
    return {"personas": int(personas) if personas is not None and personas == int(personas) else None,
            "dias": a_texto(e.get("dias")), "pago_dia": a_texto(e.get("pago_dia")), "moneda": _moneda(e.get("moneda"))}


def _mismo_insumo(insumo: dict, dicho: str) -> bool:
    d = normalizar(dicho)
    return bool(d) and (d == normalizar(insumo.get("producto_dicho") or "")
                        or normalizar(insumo.get("nombre") or "").startswith(d))


class Labor:
    tipo = "labor"
    tabla = "labor"
    nombre = "la labor"
    titulo = "labor"
    ejemplo_correccion = "«fueron 40 ha», «era el lote 5», «2 litros de glifosato» o «fue ayer»"
    campos_si_no = frozenset({"contratado", "cerrar_lote"})

    # Borrador ----------------------------------------------------------------------------------------------------

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        tipo = extraido.get("tipo") if extraido.get("tipo") in TIPOS else None
        return {
            "lote_dicho": extraido.get("lote"), "campo_dicho": extraido.get("campo"), "lote_id": None,
            "lote_nombre": None, "lote_ha": None, "opciones_lote": None,
            "tipo": tipo, "equipo": extraido.get("equipo") if extraido.get("equipo") in EQUIPOS else None,
            "tipo_nombre": None,
            "fecha": fecha.isoformat() if fecha else None, "fecha_dicha": fecha_dicha,
            "ha": a_texto(extraido.get("ha")),
            "todo_el_lote": extraido.get("todo_el_lote") is True and a_texto(extraido.get("ha")) is None,
            "cultivo_dicho": extraido.get("cultivo"), "cultivo_id": None, "cultivo_nombre": None,
            "contratado": _bool(extraido.get("contratado")),
            "personal_propio": _bool(extraido.get("personal_propio")),
            "descripcion": extraido.get("descripcion"),
            "costo": _costo(extraido.get("costo")), "temporales": _temporales(extraido.get("temporales")),
            "insumos": [_insumo(e) for e in extraido.get("insumos") or [] if e.get("producto")],
            "cerrar_lote": None,
        }

    def corregir(self, datos: dict, extraido: dict, referencia: date) -> tuple[dict, list[dict]]:
        n = copy.deepcopy(datos)
        if extraido.get("lote") or extraido.get("campo"):
            n["lote_dicho"] = extraido.get("lote") or n.get("lote_dicho")
            n["campo_dicho"] = extraido.get("campo")
            n.update(lote_id=None, lote_nombre=None, lote_ha=None, opciones_lote=None, cerrar_lote=None)
            if n.get("todo_el_lote"):
                n["ha"] = None                  # eran las ha del otro lote: se toman las del nuevo
        if extraido.get("tipo") in TIPOS:
            n["tipo"] = extraido["tipo"]
        if extraido.get("equipo") in EQUIPOS:
            n["equipo"] = extraido["equipo"]
        if extraido.get("fecha_dicha"):
            fecha = resolver_fecha(extraido["fecha_dicha"], referencia)
            n["fecha_dicha"], n["fecha"] = extraido["fecha_dicha"], fecha.isoformat() if fecha else None
        if a_texto(extraido.get("ha")) is not None:
            n["ha"], n["todo_el_lote"] = a_texto(extraido["ha"]), False
        elif extraido.get("todo_el_lote") is True:
            n["ha"], n["todo_el_lote"] = None, True
        if extraido.get("cultivo"):
            n.update(cultivo_dicho=extraido["cultivo"], cultivo_id=None, cultivo_nombre=None)
        for clave in ("contratado", "personal_propio"):
            if _bool(extraido.get(clave)) is not None:
                n[clave] = extraido[clave]
        if extraido.get("descripcion"):
            n["descripcion"] = extraido["descripcion"]
        if _costo(extraido.get("costo")):
            n["costo"] = _costo(extraido["costo"])
        if _temporales(extraido.get("temporales")):
            nuevos = _temporales(extraido["temporales"])
            n["temporales"] = {**(n.get("temporales") or {}), **{k: v for k, v in nuevos.items() if v is not None}}
        for dicho in extraido.get("insumos_quitar") or []:
            n["insumos"] = [i for i in n["insumos"] if not _mismo_insumo(i, dicho)]
        for e in extraido.get("insumos") or []:
            if not e.get("producto"):
                continue
            nuevo = _insumo(e)
            actual = next((i for i in n["insumos"] if _mismo_insumo(i, e["producto"])), None)
            if actual is None:
                n["insumos"].append(nuevo)
                continue
            if nuevo["dosis_ha"] is not None or nuevo["cantidad"] is not None:   # una reemplaza a la otra
                actual["dosis_ha"], actual["cantidad"] = nuevo["dosis_ha"], nuevo["cantidad"]
            if nuevo["unidad"] is not None:
                actual["unidad"] = nuevo["unidad"]
            for clave in ("categoria", "kg_por_bolsa"):                     # del producto nuevo (RB-28)
                if nuevo[clave] is not None:
                    actual[clave] = nuevo[clave]
                    if actual.get("nuevo"):
                        actual["nuevo"][clave] = nuevo[clave]
                        if clave == "categoria":
                            actual["nuevo"]["unidad"] = _unidad_nuevo(nuevo[clave], actual.get("unidad"))
        claves = ("lote_dicho", "campo_dicho", "tipo", "equipo", "fecha", "ha", "cultivo_dicho", "contratado",
                  "personal_propio", "descripcion", "costo", "temporales", "insumos")
        cambios = [{"campo": c, "antes": datos.get(c), "despues": n.get(c)} for c in claves if n.get(c) != datos.get(c)]
        return n, cambios

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        n = copy.deepcopy(datos)
        if campo == "lote" and datos.get("opciones_lote"):
            k = elegido(texto, len(datos["opciones_lote"]))
            if k is None:
                return None
            n.update(lote_id=datos["opciones_lote"][k]["id"], opciones_lote=None, cerrar_lote=None)
            return n
        if campo == "fecha":
            fecha = resolver_fecha(texto, referencia) if texto.strip() else None
            return {**n, "fecha": fecha.isoformat(), "fecha_dicha": texto.strip()} if fecha else None
        if campo == "ha":
            if _TODO_EL_LOTE.fullmatch(normalizar(texto)) and datos.get("lote_ha"):
                return {**n, "ha": datos["lote_ha"], "todo_el_lote": True}
            ha = numero_suelto(texto, _HA)
            return {**n, "ha": a_texto(ha)} if ha is not None else None
        if campo == "cultivo" and len(texto.split()) <= 3:
            return {**n, "cultivo_dicho": texto.strip(), "cultivo_id": None, "cultivo_nombre": None}
        if campo in ("contratado", "cerrar_lote"):
            respuesta = si_o_no(texto)
            return {**n, campo: respuesta} if respuesta is not None else None
        if campo == "descripcion" and texto.strip():
            return {**n, "descripcion": texto.strip()}
        m = re.fullmatch(r"insumo\.(\d+)(?:\.(categoria|unidad))?", campo)
        if not m:
            return None
        insumo = n["insumos"][int(m.group(1))]
        if m.group(2) is None:
            opciones = insumo.get("opciones") or []
            k = elegido(texto, len(opciones) + (1 if insumo.get("ofrecer_nuevo") else 0))
            if k is None:
                return None
            if k == len(opciones):               # "Ninguno, crearlo nuevo" (RB-28)
                insumo.update(opciones=None, ofrecer_nuevo=False, nuevo=self._nuevo(insumo))
            else:
                self._elegir_producto(insumo, opciones[k])
            return n
        nuevo = insumo.get("nuevo")
        if nuevo is None:
            return None
        if m.group(2) == "categoria":
            k = elegido(texto, len(CATEGORIAS_NUEVO))
            categoria = CATEGORIAS_NUEVO[k] if k is not None else next(
                (c for c in CATEGORIAS_NUEVO if normalizar(texto) == c), None)
            if categoria is None:
                return None
            nuevo.update(categoria=categoria, unidad=_unidad_nuevo(categoria, insumo.get("unidad")))
            return n
        k = elegido(texto, len(UNIDADES_NUEVO))
        t = normalizar(texto)
        unidad = UNIDADES_NUEVO[k][0] if k is not None else "l" if re.fullmatch(r"(en )?(litros?|l)", t) \
            else "kg" if re.fullmatch(r"(en )?(kilos?|kg|kilogramos?)", t) else None
        if unidad is None:
            return None
        nuevo["unidad"] = unidad
        return n

    # Revisión ----------------------------------------------------------------------------------------------------

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        revision = (self._resolver_lote(conn, datos) or self._resolver_tipo(conn, datos)
                    or self._faltantes(datos) or self._resolver_insumos(conn, datos)
                    or self._resolver_cultivo(conn, datos) or self._resolver_nuevos(conn, datos))
        if revision is not None:
            return revision
        try:
            resultado = []
            # Se prueba y se deshace: los productos nuevos, el cierre del lote y la labor.
            with conn.transaction() as punto:
                preparado = self._preparar(datos, hoy, self._crear_nuevos(conn, datos))
                cerrado = self._cerrar_si_hace_falta(conn, datos, hoy)
                resultado.append((op.revisar_labor(conn, preparado), cerrado))
                raise psycopg.Rollback(punto)
        except ErrorValidacion as e:
            return self._revision_del_error(datos, e)
        r, cerrado = resultado[0]
        return Revision(avisos=r.avisos, detalle=self._detalle(r.labor, cerrado, datos, ve_costos(conn)))

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta
        if falta == "lote":
            if datos.get("opciones_lote"):
                texto = "¿En qué lote?\n" + "\n".join(f"{k}. {o['nombre']}"
                                                     for k, o in enumerate(datos["opciones_lote"], 1))
            else:
                texto = "¿En qué lote fue? Decime el lote y, si hace falta, el campo."
        elif falta == "tipo":
            texto = ("¿Qué labor fue? (siembra, pulverización, fertilización, carpidor, disco, rastra cadena, "
                     "rolo picador, carpida manual u otra)")
        elif falta == "fecha":
            texto = "¿Qué día fue la labor? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif falta == "ha":
            texto = "¿Cuántas ha se trabajaron?" + (
                f" {datos['lote_nombre']} tiene {fmt_numero(datos['lote_ha'])} ha limpias: si fue todo, decime «todo»."
                if datos.get("lote_ha") else "")
        elif falta == "cultivo":
            texto = "¿Qué cultivo sembraste?"
        elif falta == "descripcion":
            texto = "¿Qué se hizo? Contámelo en pocas palabras."
        elif falta == "temporales":
            texto = "¿Cuántas personas y cuántos días trabajaron?"
        elif falta == "costo":
            texto = "¿Cuánto costó? Decime el importe, si es por ha o total, y si es en pesos o dólares."
        elif falta in self.campos_si_no:
            texto = ("¿Terminaste de cosechar? Si me decís que sí, cierro el lote el "
                     f"{formatear_fecha(date.fromisoformat(datos['fecha']))} y cargo la siembra."
                     if falta == "cerrar_lote" else "Respondé Sí o No.")
        elif falta == "bloqueo":
            texto = "Corregí el dato o cancelá la carga."
        else:
            m = re.fullmatch(r"insumo\.(\d+)(?:\.(dosis|categoria|unidad))?", falta or "")
            insumo = datos["insumos"][int(m.group(1))] if m else {}
            que = m.group(2) if m else None
            nombre = insumo.get("nombre") or (insumo.get("nuevo") or {}).get("nombre") or insumo.get("producto_dicho")
            if que == "dosis":
                texto = f"¿Cuánto {nombre} se usó? Decime la dosis por ha o el total."
            elif que == "categoria":
                texto = (f"«{nombre}» no está entre tus productos ni en el catálogo: lo agrego como nuevo. ¿Qué es?\n"
                         + "\n".join(f"{k}. {c.capitalize()}" for k, c in enumerate(CATEGORIAS_NUEVO, 1)))
            elif que == "unidad":
                texto = f"¿«{nombre}» se mide en litros o en kilos?\n" + "\n".join(
                    f"{k}. {t}" for k, (_, t) in enumerate(UNIDADES_NUEVO, 1))
            elif insumo.get("opciones"):
                lineas = [self._opcion(o) for o in insumo["opciones"]] + ([NINGUNO] if insumo.get("ofrecer_nuevo")
                                                                         else [])
                texto = f"«{insumo['producto_dicho']}»: ¿cuál?\n" + "\n".join(
                    f"{k}. {o}" for k, o in enumerate(lineas, 1))
            else:
                texto = "Decime el nombre del producto como figura en el envase, o cancelá la carga."
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        lineas = [f"Labor: {self.resumen(datos)}."] + self._dicho(datos) + revision.detalle + revision.avisos
        return "\n".join(lineas + ["¿La cargo?"])

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        """Todo en la transacción del Sí: los productos nuevos (RB-28), el cierre del lote (RN-02) y la labor."""
        preparado = self._preparar(datos, hoy, self._crear_nuevos(conn, datos))
        self._cerrar_si_hace_falta(conn, datos, hoy)
        return op.guardar_labor(conn, preparado).labor.id

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        op.anular_labor(conn, registro_id, motivo)

    def resumen(self, datos: dict) -> str:
        que = datos.get("tipo_nombre") or datos.get("tipo") or "labor sin definir"
        if datos.get("tipo") == "siembra" and datos.get("cultivo_nombre"):
            que += f" de {datos['cultivo_nombre']}"
        donde = datos.get("lote_nombre") or datos.get("lote_dicho") or "lote sin definir"
        ha = f"{fmt_numero(datos['ha'])} ha" if datos.get("ha") else "? ha"
        fecha = formatear_fecha(date.fromisoformat(datos["fecha"])) if datos.get("fecha") else "fecha sin definir"
        return f"{que} en {donde}, {ha}, el {fecha}"

    # Resolver nombres contra la base ------------------------------------------------------------------------------

    def _resolver_lote(self, conn, datos: dict) -> Revision | None:
        lotes = [(l, c.nombre) for c in listar_campos(conn) for l in c.lotes]   # sin campos archivados (RF-01)
        if datos.get("lote_id"):
            lote = next((l for l, _ in lotes if str(l.id) == datos["lote_id"]), None)
            if lote is None:                     # se archivó o borró mientras tanto
                datos.update(lote_id=None, lote_nombre=None, lote_ha=None)
                return Revision(falta="lote", error="Ese lote ya no está disponible.")
            if not datos.get("lote_nombre"):
                campo = next(c for l, c in lotes if l.id == lote.id)
                datos["lote_nombre"] = self._nombre_lote(lote.nombre, campo, lotes)
                datos["lote_ha"] = format(lote.ciclo.ha_limpias if lote.ciclo else lote.ha_limpias, "f")
            return None
        if datos.get("opciones_lote"):
            return Revision(falta="lote")
        todos = [{"id": str(l.id), "nombre": self._nombre_lote(l.nombre, c, lotes)} for l, c in lotes]
        if not datos.get("lote_dicho"):
            datos["opciones_lote"] = todos if 1 < len(todos) <= MAX_LOTES_EN_LISTA else None
            if len(todos) == 1:                  # un solo lote en el establecimiento: no hay nada que preguntar
                datos["lote_id"] = todos[0]["id"]
                return self._resolver_lote(conn, datos)
            return Revision(falta="lote")
        encontrados = self._buscar_lote(lotes, datos["lote_dicho"], datos.get("campo_dicho"))
        if len(encontrados) == 1:
            datos["lote_id"] = str(encontrados[0].id)
            return self._resolver_lote(conn, datos)
        if encontrados:
            ids = {str(l.id) for l in encontrados}
            datos["opciones_lote"] = [o for o in todos if o["id"] in ids][:MAX_LOTES_EN_LISTA]
            return Revision(falta="lote")
        datos["opciones_lote"] = todos if len(todos) <= MAX_LOTES_EN_LISTA else None
        dicho = datos["lote_dicho"] + (f" de {datos['campo_dicho']}" if datos.get("campo_dicho") else "")
        return Revision(falta="lote", error=f"No encontré el lote «{dicho}».")

    @staticmethod
    def _buscar_lote(lotes, dicho: str, campo_dicho: str | None) -> list:
        d = _norm_lote(dicho)
        if not d:
            return []
        if campo_dicho:
            c = _norm_campo(campo_dicho)
            lotes = [(l, campo) for l, campo in lotes if c and (_norm_campo(campo) == c or c in _norm_campo(campo))]
        exactos = [l for l, _ in lotes if _norm_lote(l.nombre) == d]
        if exactos:
            return exactos
        return [l for l, _ in lotes if f" {d} " in f" {_norm_lote(l.nombre)} "]

    @staticmethod
    def _nombre_lote(lote: str, campo: str, lotes) -> str:
        """Con el campo solo si hay más de un campo con lotes."""
        return f"{lote} ({campo})" if len({c for _, c in lotes}) > 1 else lote

    def _resolver_tipo(self, conn, datos: dict) -> Revision | None:
        if datos.get("tipo") is None:
            return Revision(falta="tipo")
        fila = conn.execute("select nombre from tipo_labor where codigo = %s", (self._codigo(datos),)).fetchone()
        datos["tipo_nombre"] = fila[0] if fila else None
        return None

    @staticmethod
    def _faltantes(datos: dict) -> Revision | None:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        if datos.get("ha") is None and datos.get("lote_ha"):
            # Sin ha dichas se asume todo el lote (las ha limpias de su ciclo): casi siempre es así. Si fue una parte,
            # se corrige ("fueron 30 ha"); la confirmación muestra las ha. Solo se pregunta si el lote no tiene ha.
            datos["ha"], datos["todo_el_lote"] = datos["lote_ha"], True
        if datos.get("ha") is None:
            return Revision(falta="ha")
        if datos["tipo"] == "otra" and not (datos.get("descripcion") or "").strip():
            return Revision(falta="descripcion")
        return None

    def _resolver_insumos(self, conn, datos: dict) -> Revision | None:
        for n, insumo in enumerate(datos["insumos"]):
            if insumo.get("producto_id") or insumo.get("catalogo_id") or insumo.get("nuevo"):
                pass
            elif insumo.get("opciones"):
                return Revision(falta=f"insumo.{n}")
            else:
                encontrados = buscar_productos(conn, insumo["producto_dicho"])
                exactos = [e for e in encontrados if e.similitud >= 1]
                if len(encontrados) == 1 or len(exactos) == 1:        # RB-26: una sola coincidencia, directo
                    self._elegir_producto(insumo, self._como_opcion(exactos[0] if exactos else encontrados[0]))
                elif encontrados:
                    # RB-26: varios con ese nombre. RB-28: si ninguno es exacto, también "Ninguno, crearlo nuevo".
                    insumo["opciones"] = [self._como_opcion(e) for e in encontrados[:RESULTADOS]]
                    insumo["ofrecer_nuevo"] = not exactos
                    return Revision(falta=f"insumo.{n}")
                else:                                                # RB-28: no está en ningún lado, se crea
                    insumo["nuevo"] = self._nuevo(insumo)
            if insumo.get("dosis_ha") is None and insumo.get("cantidad") is None:
                return Revision(falta=f"insumo.{n}.dosis")
        return None

    def _resolver_cultivo(self, conn, datos: dict) -> Revision | None:
        if datos["tipo"] != "siembra" or datos.get("cultivo_id"):
            return None
        cultivos = listar_cultivos(conn)
        if datos.get("cultivo_dicho"):
            d = normalizar(datos["cultivo_dicho"])
            cultivo = next((c for c in cultivos if normalizar(c.nombre) == d), None)
            if cultivo is None:
                return Revision(falta="cultivo", error=f"No conozco el cultivo «{datos['cultivo_dicho']}».")
        else:
            # Si no se dijo, sale de la semilla, si hay una sola (RB-08: no se pregunta lo que ya se sabe).
            de_semillas = {i["cultivo_id"] for i in datos["insumos"] if i.get("cultivo_id")}
            if len(de_semillas) != 1:
                return Revision(falta="cultivo")
            cultivo = next((c for c in cultivos if str(c.id) == de_semillas.pop()), None)
            if cultivo is None:
                return Revision(falta="cultivo")
        datos["cultivo_id"], datos["cultivo_nombre"] = str(cultivo.id), cultivo.nombre
        return None

    @staticmethod
    def _nuevo(insumo: dict) -> dict:
        """RB-28: el producto nuevo con lo que se deduce de lo dicho; lo que falte se pregunta."""
        dicho = " ".join(insumo["producto_dicho"].split())
        categoria = insumo.get("categoria")
        return {"nombre": dicho[:1].upper() + dicho[1:], "categoria": categoria,
                "unidad": _unidad_nuevo(categoria, insumo.get("unidad")), "kg_por_bolsa": insumo.get("kg_por_bolsa"),
                "kg_tipico": False}

    def _resolver_nuevos(self, conn, datos: dict) -> Revision | None:
        """Lo que hace falta para crear cada producto nuevo: categoría, unidad y, en semillas, cultivo y kg por bolsa.
        Las semillas van en una siembra de su cultivo (RN-36): toman el de la siembra. El kg por bolsa, si no se
        dice, es el peso típico del cultivo en el catálogo, sin preguntar (decisión del 6/12/2026)."""
        for n, insumo in enumerate(datos["insumos"]):
            nuevo = insumo.get("nuevo")
            if nuevo is None:
                continue
            if nuevo.get("categoria") is None:
                return Revision(falta=f"insumo.{n}.categoria")
            if nuevo.get("unidad") is None:
                return Revision(falta=f"insumo.{n}.unidad")
            if nuevo["categoria"] != "semilla":
                continue
            if datos["tipo"] != "siembra":
                return Revision(falta="bloqueo", error=f"La semilla {nuevo['nombre']} solo se usa en una siembra.")
            nuevo["cultivo_id"] = datos["cultivo_id"]
            if nuevo.get("kg_por_bolsa") is None:
                # El peso más común entre las semillas de ese cultivo en el catálogo.
                fila = conn.execute(
                    "select kg_por_bolsa from catalogo_producto where activo and categoria = 'semilla' "
                    "and cultivo_id = %s and kg_por_bolsa is not null "
                    "group by kg_por_bolsa order by count(*) desc, kg_por_bolsa limit 1",
                    (datos["cultivo_id"],)).fetchone()
                if fila is None:             # falta el dato en el catálogo (lo carga el administrador)
                    return Revision(falta="bloqueo", error=f"El catálogo no tiene el peso típico de la bolsa de "
                                                           f"{datos['cultivo_nombre']}.")
                nuevo["kg_por_bolsa"], nuevo["kg_tipico"] = format(fila[0], "f"), True
        return None

    @staticmethod
    def _crear_nuevos(conn, datos: dict) -> dict[int, UUID]:
        """Crea los productos nuevos, sin precio: quedan pendientes para el dueño (RN-30, RB-19). Devuelve sus ids
        por número de insumo. Va en la misma transacción que la labor (RB-28)."""
        ids = {}
        for n, insumo in enumerate(datos["insumos"]):
            nuevo = insumo.get("nuevo")
            if nuevo is None:
                continue
            try:
                ids[n] = crear_producto(conn, nombre=nuevo["nombre"], categoria=nuevo["categoria"],
                                        unidad=nuevo["unidad"], cultivo_id=_uuid(nuevo.get("cultivo_id")),
                                        kg_por_bolsa=nuevo.get("kg_por_bolsa"))
            except ErrorValidacion as e:
                raise ErrorValidacion(f"{nuevo['nombre']}: {e}", "bloqueo") from None
        return ids

    @staticmethod
    def _como_opcion(e) -> dict:
        return {"producto_id": str(e.producto_id) if e.producto_id else None,
                "catalogo_id": str(e.catalogo_id) if e.catalogo_id else None, "nombre": e.nombre,
                "unidad": e.unidad, "cultivo_id": str(e.cultivo_id) if e.cultivo_id else None,
                "precio_usd": a_texto(e.precio_usd) if e.precio_usd is not None else None}

    @staticmethod
    def _elegir_producto(insumo: dict, opcion: dict) -> None:
        insumo.update(producto_id=opcion["producto_id"], catalogo_id=opcion["catalogo_id"], nombre=opcion["nombre"],
                      unidad_producto=opcion["unidad"], cultivo_id=opcion["cultivo_id"],
                      precio_usd=opcion.get("precio_usd"), opciones=None, ofrecer_nuevo=False)

    @staticmethod
    def _opcion(o: dict) -> str:
        """Nombre visible y precio (sin precio para quien no ve costos: ya viene sin él, RB-18)."""
        precio = f" (US$ {fmt_numero(o['precio_usd'])} por {_POR.get(o['unidad'], o['unidad'])})" \
            if o.get("precio_usd") is not None else ""
        return o["nombre"] + precio

    # Preparar y ejecutar -----------------------------------------------------------------------------------------

    @staticmethod
    def _codigo(datos: dict) -> str:
        """RN-11: toda pulverización tiene equipo; mosquito, salvo que se diga dron o avión."""
        return f"pulverizacion_{datos.get('equipo') or 'mosquito'}" if datos["tipo"] == "pulverizacion" \
            else datos["tipo"]

    def _preparar(self, datos: dict, hoy: date, nuevos: dict[int, UUID]) -> op.DatosLabor:
        """`nuevos`: los ids de los productos recién creados, por número de insumo."""
        insumos = []
        for n, i in enumerate(datos["insumos"]):
            unidad = i.get("unidad") or i.get("unidad_producto") or (i.get("nuevo") or {}).get("unidad")
            dosis, cantidad = i.get("dosis_ha"), i.get("cantidad")
            if unidad in _CONVERSION:            # 800 cc son 0,8 l; 500 g son 0,5 kg
                unidad, factor = _CONVERSION[unidad]
                dosis = None if dosis is None else format(Decimal(dosis) * factor, "f")
                cantidad = None if cantidad is None else format(Decimal(cantidad) * factor, "f")
            producto = nuevos.get(n) or _uuid(i.get("producto_id"))
            insumos.append(op.preparar_insumo(n, producto, None if producto else _uuid(i.get("catalogo_id")), unidad,
                                              dosis, cantidad))
        temporales = None
        if datos.get("temporales"):
            t = datos["temporales"]
            temporales = op.preparar_temporales(t.get("personas"), t.get("dias"), t.get("pago_dia"), t.get("moneda"))
        costo = datos.get("costo") or {}
        return op.preparar_labor(
            hoy=hoy, lote_id=_uuid(datos.get("lote_id")), tipo_labor=self._codigo(datos),
            fecha=date.fromisoformat(datos["fecha"]), ha=datos.get("ha"),
            contratado=bool(datos.get("contratado")), personal_propio=bool(datos.get("personal_propio")),
            cultivo_id=_uuid(datos.get("cultivo_id")) if datos["tipo"] == "siembra" else None,
            descripcion=datos.get("descripcion"), moneda=costo.get("moneda") or "USD",
            precio_ha_declarado=costo.get("importe") if costo.get("por") == "ha" else None,
            costo_declarado=costo.get("importe") if costo.get("por") == "total" else None,
            insumos=insumos, temporales=temporales)

    @staticmethod
    def _cerrar_si_hace_falta(conn, datos: dict, hoy: date) -> str | None:
        """RN-02: la siembra con otro cultivo abierto, después del "terminé de cosechar": se cierra el lote en la
        fecha de la siembra. Devuelve el nombre del ciclo cerrado, o None si no hubo que cerrar."""
        if datos["tipo"] != "siembra" or not datos.get("cerrar_lote"):
            return None
        lote = obtener_lote(conn, UUID(datos["lote_id"]))
        ciclo = lote.ciclo
        if ciclo is None or ciclo.estado != "abierto" or str(ciclo.cultivo_id) == datos.get("cultivo_id"):
            return None
        op.cerrar_lote(conn, lote.id, date.fromisoformat(datos["fecha"]), hoy)
        return ciclo.nombre

    def _revision_del_error(self, datos: dict, e: ErrorValidacion) -> Revision:
        """La regla que rechazó la carga, como pregunta (RB-08)."""
        error = str(e)
        if e.codigo == "equipo_no_propio":
            if datos.get("contratado") is None:
                return Revision(falta="contratado", error=error)
            return Revision(falta="bloqueo", error=error.split(":")[0] + ": sin contratar no se puede cargar.")
        if e.codigo == "otro_ciclo_abierto" and datos["tipo"] == "siembra":
            if datos.get("cerrar_lote") is None:
                return Revision(falta="cerrar_lote", error=error)
            return Revision(falta="bloqueo", error=error)
        if e.codigo == "ciclo_cerrado":
            return Revision(falta="fecha", error=error)                 # RB-23, HU-20
        campo = e.campo or ""
        if campo in ("fecha", "ha", "descripcion"):
            return Revision(falta=campo, error=error)
        if campo == "cultivo_id":
            datos.update(cultivo_id=None, cultivo_nombre=None)
            return Revision(falta="cultivo", error=error)
        m = re.fullmatch(r"insumos\.(\d+)\.(dosis_ha|cantidad|unidad)", campo)
        if m:
            return Revision(falta=f"insumo.{m.group(1)}.dosis", error=error)
        if campo.startswith("temporales"):
            return Revision(falta="temporales", error=error)
        if campo.startswith("costo_real"):
            return Revision(falta="costo", error=error)
        return Revision(falta="bloqueo", error=error)

    # Confirmación ------------------------------------------------------------------------------------------------

    @staticmethod
    def _dicho(datos: dict) -> list[str]:
        """Lo que dijo la persona sobre cómo se hizo. Los importes dichos se repiten también al encargado sin
        costos: son su dato y así puede corregir uno mal entendido (decisión del 6/12/2026)."""
        lineas = []
        costo = datos.get("costo")
        dicho = (f": {fmt_plata(costo['importe'], costo.get('moneda') or 'USD')}"
                 f"{' por ha' if costo['por'] == 'ha' else ' en total'}") if costo else ""
        if datos.get("contratado"):
            lineas.append(f"Contratada{dicho}.")
        elif costo:
            lineas.append(f"Costo{dicho}.")
        if datos.get("personal_propio"):
            lineas.append("Con personal propio.")
        t = datos.get("temporales")
        if t:
            partes = [f"{t['personas']} personas" if t.get("personas") else None,
                      f"{fmt_numero(t['dias'])} días" if t.get("dias") else None,
                      f"{fmt_plata(t['pago_dia'], t.get('moneda') or 'ARS')} por día cada una"
                      if t.get("pago_dia") else None]
            lineas.append("Temporales: " + ", ".join(p for p in partes if p) + ".")
        if datos.get("tipo") == "otra" and datos.get("descripcion"):
            lineas.append(f"Qué se hizo: {datos['descripcion']}.")
        return lineas

    @staticmethod
    def _detalle(labor: op.Labor, cerrado: str | None, datos: dict, costos: bool) -> list[str]:
        """Cómo queda, según la base: insumos con dosis y total (RN-13) y cómo queda guardado un producto que se
        agrega (RB-19, RB-28), ciclo y, para quien ve costos, el costo."""
        lineas = []
        for i, dicho in zip(labor.insumos, datos["insumos"], strict=True):   # en el mismo orden en que se cargan
            total = f"{fmt_numero(i.cantidad_producto)} {_UNIDAD.get(i.unidad_producto, i.unidad_producto)}"
            linea = (f"- {i.producto}: {fmt_numero(i.dosis_ha, 4)} {_UNIDAD.get(i.unidad, i.unidad)}/ha "
                     f"({total} en total).")
            nuevo = dicho.get("nuevo")
            if nuevo:
                tipico = f", el peso típico de {datos['cultivo_nombre']}" if nuevo.get("kg_tipico") else ""
                como = (f"semilla de {datos['cultivo_nombre']}, en bolsas de {fmt_numero(nuevo['kg_por_bolsa'])} "
                        f"kg{tipico}" if nuevo["categoria"] == "semilla"
                        else f"{nuevo['categoria']}, en {'litros' if nuevo['unidad'] == 'l' else 'kilos'}")
                linea += f" Producto nuevo: {como}, sin precio (queda pendiente para el dueño)."
            elif dicho.get("catalogo_id") and not dicho.get("producto_id"):
                precio = (f" a US$ {fmt_numero(dicho['precio_usd'])} por {_POR.get(i.unidad_producto)}"
                          if costos and dicho.get("precio_usd") is not None else "")
                linea += f" Lo agrego del catálogo{precio}."
            lineas.append(linea)
        if cerrado:
            lineas.append(f"Antes cierro el ciclo de {cerrado}, el "
                          f"{formatear_fecha(date.fromisoformat(datos['fecha']))}.")
        if labor.ciclo_estado != "en_preparacion":
            lineas.append(f"Ciclo: {labor.ciclo}.")
        elif labor.ciclo in ("en preparación", "sin cultivo"):
            lineas.append("Ciclo: en preparación, sin cultivo.")
        else:
            lineas.append(f"Ciclo: {labor.ciclo}, en preparación.")
        if labor.costos is not None and not labor.costos.costo_incompleto:     # RB-18, HU-01, HU-08
            lineas.append(f"Costo: US$ {fmt_numero(labor.costos.costo_total_usd)} "
                          f"(US$ {fmt_numero(labor.costos.costo_total_ha_usd)} por ha).")
        return lineas
