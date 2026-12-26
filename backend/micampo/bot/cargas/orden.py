"""La orden de trabajo para el plaguero, por WhatsApp (23/12/2026; mejoras de diciembre, punto B; RB-07, RB-08, RB-18, RB-26,
RB-28).

"Armame la orden para Las 80 con el mosquito: glifosato 2,5, sulfentrazone 1 y aceite 1." El lote, las ha y los productos se
resuelven con las reglas de la labor; lo propio de la orden es el equipo (mosquito o dron), el tanque y el caldo. Van los
que cargó el dueño, salvo que se digan otros para esa orden; si no hay, se preguntan: nunca se calcula con un ejemplo.

No mueve stock ni costos, así que no pide el Sí (diseño, punto B): cuando no le falta nada, el worker la guarda y manda su
texto. Lo único que se confirma es un producto que no está en ningún lado: sin esa pregunta, un nombre mal escuchado
quedaría creado. Para cambiar una orden ya hecha se anula y se hace otra (RN-09).

"Hecho" no es de acá: carga una labor (ver Labor.de_una_orden).

Datos del borrador: los de la labor (labor.py) y además
    {"tanque", "caldo" (litros dichos para esta orden; None: los del equipo),
     "orden": "Orden 001", "numero", "reemplaza_a": "Orden 001" | None, "tanque_guardado": bool   (al guardarla)}
Cada insumo puede llevar "otro_nombre": true (no era nuevo: falta que diga cómo se llama), y uno nuevo, "confirmado".
"""
import copy
import re
from datetime import date
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.cargas import productos as prod_bot
from micampo.bot.cargas.comun import a_texto, fmt_numero, numero_suelto, si_o_no
from micampo.bot.cargas.labor import _CONVERSION, _POR_HA, _UNIDADES_DOSIS, Labor, _nombre_insumo, _uuid, numeros_de_orden
from micampo.bot.textos import ORDEN_CANCELADA, normalizar
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import ordenes as op

# Lo que puede acompañar al número de cada dato. Lo que es del otro («60 por ha» cuando se preguntó el tanque) no está:
# eso lo lee el modelo. El nombre del equipo se acepta solo si es el de la orden.
_LITROS = {"tanque": "del?|es|son|eran?|unos?|el|un|l|lts?|litros?|tanque",
           "caldo": "del?|es|son|eran?|unos?|el|un|l|lts?|litros?|caldo|por|x|cada|ha|has|hectareas?"}
_DOSIS = rf"{_POR_HA}|\b(?:{'|'.join(p for _, p in _UNIDADES_DOSIS)}|de|es|son|van|a)\b"
_INSUMO = re.compile(r"insumo\.(\d+)(?:\.(dosis|categoria|unidad|parecido|nuevo))?")

# «Hecho»: solo estas palabras, con al menos una de las primeras.
_HECHO = {"hecho", "hecha", "hechos", "hechas", "termino", "terminado", "terminada", "terminaron"}
_SOLO_HECHO = _HECHO | {"eh", "bueno", "che", "ya", "listo", "ok", "dale", "si", "esta", "estan", "quedo", "todo", "con", "el",
                        "plaguero", "la", "las", "orden", "ordenes", "numero"}
# «Mandamela en PDF», «pasame el pdf de la orden 3»: lo que quede después de sacar esto tiene que ser el lote.
_PEDIDO_PDF = set("""pdf che dale si bueno me podes mandar mandame mandamela mandamelas mandamelo pasar pasame pasamela
                     pasamelas pasamelo enviar enviame enviamela enviamelas quiero necesito un una el la los las lo en de del para
                     por favor porfa orden ordenes numero esa ese ultima ahora tambien y""".split())


def es_hecho(texto: str | None) -> bool:
    """«Hecho», «ya terminó el plaguero», «hecha la orden 3». Con otro dato («hecho, fueron 75 ha») lo lee el modelo."""
    palabras = set(normalizar(texto or "").split())
    if "orden" in palabras:
        palabras = {p for p in palabras if not p.isdigit()}
    return bool(palabras & _HECHO) and palabras <= _SOLO_HECHO


def pide_pdf(texto: str | None) -> set[str] | None:
    """Lo que dice de más un pedido de PDF (el lote), o None si no es un pedido de PDF."""
    t = normalizar(texto or "")
    if "pdf" not in t.split():
        return None
    numeros = {str(n) for n in numeros_de_orden(texto)}
    return {p for p in t.split() if p not in _PEDIDO_PDF and p.lstrip("0") not in numeros}


class Orden(Labor):
    tipo = "orden"
    tabla = "orden_trabajo"
    nombre = "la orden"
    titulo = "orden"
    ejemplo_correccion = "«el glifosato era 3» o «es con el dron»"
    campos_si_no = frozenset()
    cancelada = ORDEN_CANCELADA

    # Borrador ----------------------------------------------------------------------------------------------------

    aclara_dosis = False

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        datos = super().desde_extraccion({**extraido, "tipo": "pulverizacion"}, referencia)
        return {**datos, "tanque": a_texto(extraido.get("tanque")), "caldo": a_texto(extraido.get("caldo"))}

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        sin_nombre = next((i for i in datos["insumos"] if i.get("otro_nombre")), None)
        dicho = next((e["producto"] for e in extraido.get("insumos") or [] if e.get("producto")), None)
        if sin_nombre and dicho:                 # dijo cómo se llama el que no era nuevo
            datos = copy.deepcopy(datos)
            self._renombrar(next(i for i in datos["insumos"] if i.get("otro_nombre")), dicho)
        n, cambios = super().corregir(datos, extraido, referencia, texto=texto, campo=campo)
        if sin_nombre and dicho:
            cambios.append({"campo": "producto", "antes": sin_nombre["producto_dicho"], "despues": dicho})
        for clave in ("tanque", "caldo"):
            if a_texto(extraido.get(clave)) is not None and a_texto(extraido[clave]) != datos.get(clave):
                n[clave] = a_texto(extraido[clave])
                cambios.append({"campo": clave, "antes": datos.get(clave), "despues": n[clave]})
        return n, cambios

    @staticmethod
    def _renombrar(insumo: dict, dicho: str) -> None:
        insumo.update(producto_dicho=dicho, otro_nombre=False)

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        n = copy.deepcopy(datos)
        if campo == "equipo":
            palabras = normalizar(texto).split()
            dichos = [e for e in op.EQUIPOS if e in palabras]
            return {**n, "equipo": dichos[0]} if len(dichos) == 1 and len(palabras) <= 4 else None
        if campo in _LITROS:
            litros = numero_suelto(texto, rf"\b(?:{_LITROS[campo]}|{datos['equipo']})\b")
            return {**n, campo: a_texto(litros)} if litros is not None else None
        m = _INSUMO.fullmatch(campo)
        insumo, que = (n["insumos"][int(m.group(1))], m.group(2)) if m else (None, None)
        if que == "nuevo":
            es_nuevo = si_o_no(texto)
            if es_nuevo is None:
                return None
            if es_nuevo:
                insumo["nuevo"]["confirmado"] = True
            else:
                insumo.update(nuevo=None, otro_nombre=True)
            return n
        if insumo and que is None and insumo.get("otro_nombre"):
            if len(texto.split()) > 5:
                return None
            self._renombrar(insumo, texto.strip(" ."))
            return n
        directa = super().respuesta_directa(datos, campo, texto, referencia)
        if directa is None and que == "dosis":   # se preguntó por ha: «2,5» alcanza
            dosis = numero_suelto(texto, _DOSIS)
            if dosis is None:
                return None
            unidad = next((u for u, patron in _UNIDADES_DOSIS if re.search(rf"\b(?:{patron})\b", normalizar(texto))), None)
            insumo.update(dosis_ha=a_texto(dosis), cantidad=None, unidad=unidad or insumo.get("unidad"))
            return n
        if directa is not None and insumo and que != "dosis":
            nuevo = directa["insumos"][int(m.group(1))].get("nuevo")
            if nuevo:                            # eligió «crearlo nuevo», o dijo qué es
                nuevo["confirmado"] = True
        return directa

    # Revisión ----------------------------------------------------------------------------------------------------

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        revision = (self._resolver_lote(conn, datos) or self._faltantes(datos)
                    or (Revision(falta="equipo", opciones=[(e, op.NOMBRE_EQUIPO[e]) for e in op.EQUIPOS])
                        if datos.get("equipo") not in op.EQUIPOS else None)
                    or (Revision(falta="insumos") if not datos["insumos"] else None)
                    or (Revision(falta="cantidad_suelta") if datos.get("cantidad_suelta") else None)
                    or self._sin_nombre(datos)
                    or self._resolver_insumos(conn, datos) or self._resolver_nuevos(conn, datos) or self._confirmar_nuevos(datos)
                    or next((Revision(falta=clave) for clave, litros in self._litros(conn, datos).items() if litros is None), None))
        if revision is not None:
            return revision
        if datos.get("lotes"):                   # lo que falta es de cada lote: se mira al separarlos
            return Revision()
        try:
            with conn.transaction(force_rollback=True):
                op.cargar_orden(conn, self._orden(conn, datos, hoy))
        except ErrorValidacion as e:
            return self._revision_del_error(datos, e)
        return Revision()

    @staticmethod
    def _sin_nombre(datos: dict) -> Revision | None:
        return next((Revision(falta=f"insumo.{n}") for n, i in enumerate(datos["insumos"]) if i.get("otro_nombre")), None)

    @staticmethod
    def _confirmar_nuevos(datos: dict) -> Revision | None:
        return next((Revision(falta=f"insumo.{n}.nuevo", opciones=[("si", "Sí"), ("no", "No")])
                     for n, i in enumerate(datos["insumos"]) if i.get("nuevo") and not i["nuevo"].get("confirmado")), None)

    @staticmethod
    def _litros(conn, datos: dict) -> dict[str, object]:
        """El tanque y el caldo de esta orden: los que se dijeron o, si no, los que cargó el dueño para ese equipo."""
        propio = op.equipos(conn).get(datos["equipo"])
        return {"tanque": datos.get("tanque") or (propio and propio.tanque_l),
                "caldo": datos.get("caldo") or (propio and propio.caldo_l_ha)}

    def _orden(self, conn, datos: dict, hoy: date) -> op.DatosOrden:
        nuevos = self._crear_nuevos(conn, datos)
        ha, insumos = Decimal(datos["ha"]), []
        for n, i in enumerate(datos["insumos"]):
            dosis = Decimal(i["dosis_ha"] or i["cantidad"])
            if i["dosis_ha"] is None and ha > 0:                      # dijo el total
                dosis /= ha
            _, factor = _CONVERSION.get(i.get("unidad"), (None, Decimal(1)))
            producto = nuevos.get(n) or _uuid(i.get("producto_id"))
            insumos.append(op.preparar_insumo(n, producto, None if producto else _uuid(i.get("catalogo_id")), dosis * factor))
        return op.preparar_orden(hoy=hoy, lote_id=UUID(datos["lote_id"]), ha=ha, equipo=datos["equipo"],
                                 **self._litros(conn, datos), insumos=insumos)

    def _revision_del_error(self, datos: dict, e: ErrorValidacion) -> Revision:
        dosis = re.fullmatch(r"insumos\.(\d+)\.dosis_ha", e.campo or "")
        return Revision(falta=f"insumo.{dosis.group(1)}.dosis" if dosis else e.campo if e.campo in ("ha", "tanque", "caldo")
                        else "bloqueo", error=str(e))

    def pregunta(self, datos: dict, revision: Revision) -> str:
        falta = revision.falta
        m = _INSUMO.fullmatch(falta or "")
        insumo = datos["insumos"][int(m.group(1))] if m else {}
        if falta == "lote":
            texto = "¿Para qué lote es?" + "".join(f"\n{k}. {o['nombre']}" for k, o in enumerate(datos.get("opciones_lote") or [], 1))
        elif falta == "ha":
            texto = "¿Cuántas ha son?"
        elif falta == "equipo":
            texto = "¿Con qué se aplica?"
        elif falta == "insumos":
            texto = "¿Qué productos lleva y con qué dosis por ha?"
        elif falta == "tanque":
            texto = f"¿De cuántos litros es el tanque del {datos['equipo']}?"
        elif falta == "caldo":
            texto = "¿Cuántos litros de caldo por ha?"
        elif m and m.group(2) == "dosis":
            unidad = insumo.get("unidad_producto") or (insumo.get("nuevo") or {}).get("unidad")
            texto = f"¿Qué dosis de {_nombre_insumo(insumo)} por ha?" + (
                f" Decímela en {prod_bot.EN_UNIDAD[unidad]}." if unidad in prod_bot.EN_UNIDAD else "")
        elif m and m.group(2) == "nuevo":
            nuevo = insumo["nuevo"]
            como = nuevo["categoria"] if nuevo["categoria"] != "otro" else "producto"
            texto = (f"«{nuevo['nombre']}» no está entre tus productos ni en el catálogo. ¿Lo agrego como {como}, en "
                     f"{prod_bot.EN_UNIDAD[nuevo['unidad']]}?")
        else:
            return super().pregunta(datos, revision)
        return f"{revision.error} {texto}" if revision.error else texto

    # Guardarla ---------------------------------------------------------------------------------------------------

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        sin_tanque = datos["equipo"] not in op.equipos(conn)
        orden_id = op.cargar_orden(conn, self._orden(conn, datos, hoy))
        o = op.obtener_orden(conn, orden_id)
        datos.update(reemplaza_a=datos.get("orden"), orden=o.nombre, numero=o.numero,
                     tanque_guardado=sin_tanque and o.equipo in op.equipos(conn))
        return orden_id

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        op.anular_orden(conn, registro_id, motivo)

    def resumen(self, datos: dict) -> str:
        lotes = datos.get("lotes")
        partes = [f"{len(lotes)} lotes ({', '.join(o['nombre'] for o in lotes)})" if lotes
                  else datos.get("lote_nombre") or datos.get("lote_dicho") or "lote sin definir"]
        if datos.get("ha"):
            partes.append(f"{fmt_numero(datos['ha'])} ha")
        if datos.get("equipo"):
            partes.append(f"con {datos['equipo']}")
        return ", ".join(partes) + (f" ({datos['orden']})" if datos.get("orden") else "")
