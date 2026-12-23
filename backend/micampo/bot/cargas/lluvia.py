"""Lluvia por el bot (RF-35, RB-07, RB-08, RB-25).

Datos del borrador: {"mm": "20.0" | None, "fecha": "2026-12-03" | None, "fecha_dicha": "ayer" | None}.
Una fecha dicha que no se entiende deja "fecha" en None y se pregunta. Sin fecha dicha vale el día del mensaje
(decisión del equipo, 3/12/2026). Si ese día ya hay lluvia cargada, se avisa sin frenar (decisión del 3/12/2026).

Puntos de lluvia (pedido del 22/12/2026), solo si se nombra un lugar:
- "punto_dicho": como lo dijo la persona. `revisar` lo busca y completa "punto_id" y "punto" (el nombre), o
  "punto_nuevo" si no existe: se crea con el Sí, y la confirmación lo avisa.
- Los puntos que no se nombran cuentan como 0 ese día (pedido del 23/12/2026): la confirmación lo dice, con el promedio.
- "mediciones": [{"punto_dicho", "mm"}], lo del mismo día en varios lugares, hasta que `separar` lo pasa a una carga por
  lugar, unidas por "varios" (como una labor en varios lotes), que se confirman en un solo bloque con el promedio.
"""
import re
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import psycopg

from micampo.bot.cargas import Revision
from micampo.bot.textos import LA_CARGO
from micampo.fechas import formatear_fecha, nota_fecha, resolver_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones.lluvias import (DiaLluvia, anular_lluvia, avisos_lluvia, cargar_lluvia, dia_de_lluvia,
                                         formatear_mm, normalizar_mm, validar_lluvia)
from micampo.operaciones.puntos_lluvia import LARGO_MAXIMO, buscar_punto, clave, crear_punto, es_general

_NUMERO = re.compile(r"^\s*(?:fueron|son|cayeron|llovieron|llovio)?\s*(\d+(?:[.,]\d+)?)\s*(?:mm|milimetros?|milímetros?)?\s*$",
                     re.IGNORECASE)


def _mm_texto(valor) -> str | None:
    if valor is None:
        return None
    try:
        return str(normalizar_mm(valor))
    except ErrorValidacion:
        return str(valor)


def _fmt_mm(mm: str) -> str:
    return mm.removesuffix(".0").replace(".", ",")


_LUGAR = re.compile(r"^\s*(?:en|es|fue|era)\s+(?:en\s+)?(?=\S)", re.IGNORECASE)
_RESUELTO = ("punto_id", "punto", "punto_nuevo")
PALABRAS_PUNTO = 5


def _nombre_nuevo(dicho: str) -> str:
    """Cómo queda un punto que se crea por el bot: «en lo de gustavo» es «Gustavo»."""
    limpio = re.sub(r"^(?:en\s+)?(?:lo\s+de\s+)?(?=\S)", "", " ".join(dicho.split()), flags=re.IGNORECASE)
    return limpio[:1].upper() + limpio[1:]


def _poner_punto(datos: dict, dicho: str | None) -> None:
    """Cambia el lugar dicho. Sin lugar, o «en general», queda sin punto."""
    for k in ("punto_dicho", *_RESUELTO):
        datos.pop(k, None)
    if dicho and dicho.strip() and not es_general(dicho):
        datos["punto_dicho"] = dicho.strip()


def _leer_puntos(extraido: dict) -> list[dict]:
    """Los lugares con sus mm que trajo el modelo: los de «puntos» o el único que se nombró."""
    return [{"punto_dicho": p.get("punto"), "mm": _mm_texto(p.get("mm"))} for p in extraido.get("puntos") or []
            if p.get("punto") or p.get("mm") is not None]


def _y(nombres: list[str]) -> str:
    """"Casa, Rivas y Estancia"."""
    return " y ".join([", ".join(nombres[:-1]), nombres[-1]] if len(nombres) > 1 else nombres)


class Lluvia:
    tipo = "lluvia"
    tabla = "lluvia"
    nombre = "la lluvia"
    titulo = "lluvia"
    ejemplo_correccion = "«fueron 25 mm» o «fue ayer»"
    campos_si_no = frozenset()

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict:
        fecha_dicha = extraido.get("fecha_dicha")
        fecha = resolver_fecha(fecha_dicha, referencia)
        datos = {"mm": _mm_texto(extraido.get("mm")), "fecha": fecha.isoformat() if fecha else None,
                 "fecha_dicha": fecha_dicha}
        _poner_punto(datos, extraido.get("punto"))
        self._poner_puntos(datos, _leer_puntos(extraido))
        return datos

    @staticmethod
    def _poner_puntos(datos: dict, puntos: list[dict]) -> None:
        if len(puntos) == 1:
            _poner_punto(datos, puntos[0]["punto_dicho"])
            datos["mm"] = puntos[0]["mm"] or datos["mm"]
        elif puntos:
            _poner_punto(datos, None)
            datos.update(mm=None, mediciones=puntos)

    def separar(self, datos: dict) -> list[dict] | None:
        """Una carga por lugar, cuando se dijeron varios. None si es una sola."""
        if not datos.get("mediciones"):
            return None
        varios, cargas = uuid4().hex[:8], []
        for m in datos["mediciones"]:
            carga = {"mm": m["mm"], "fecha": datos["fecha"], "fecha_dicha": datos.get("fecha_dicha"), "varios": varios}
            _poner_punto(carga, m["punto_dicho"])
            cargas.append(carga)
        return cargas

    @staticmethod
    def de_un_lote(extraido: dict) -> bool:
        """Si una corrección es propia de un lugar (los mm, el lugar): no vale para todos los del mismo mensaje."""
        return bool(extraido.get("mm") is not None or extraido.get("punto") or extraido.get("puntos"))

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        nuevos = dict(datos)
        if extraido.get("mm") is not None:
            nuevos["mm"] = _mm_texto(extraido["mm"])
        if extraido.get("fecha_dicha"):
            fecha = resolver_fecha(extraido["fecha_dicha"], referencia)
            nuevos["fecha_dicha"] = extraido["fecha_dicha"]
            nuevos["fecha"] = fecha.isoformat() if fecha else None
        actuales = {clave(datos[k]) for k in ("punto_dicho", "punto") if datos.get(k)}
        if extraido.get("punto") and clave(extraido["punto"]) not in actuales:
            _poner_punto(nuevos, extraido["punto"])
        puntos = _leer_puntos(extraido)
        if puntos and actuales:                  # «en Rivas 25 y en la casa 18»: a cada carga, lo de su lugar
            mio = next((p for p in puntos if clave(p["punto_dicho"] or "") in actuales), None)
            if mio and mio["mm"]:
                nuevos["mm"] = mio["mm"]
        else:
            self._poner_puntos(nuevos, puntos)
        cambios = [{"campo": c, "antes": datos.get(k), "despues": nuevos.get(k)}
                   for c, k in (("mm", "mm"), ("fecha", "fecha"), ("punto", "punto_dicho"), ("puntos", "mediciones"))
                   if nuevos.get(k) != datos.get(k)]
        return nuevos, cambios

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        if campo == "mm":
            m = _NUMERO.match(texto)
            return {**datos, "mm": _mm_texto(m.group(1))} if m else None
        if campo == "fecha":
            fecha = resolver_fecha(texto, referencia) if texto.strip() else None
            return {**datos, "fecha": fecha.isoformat(), "fecha_dicha": texto.strip()} if fecha else None
        if campo == "punto" and 0 < len(texto.split()) <= PALABRAS_PUNTO and "?" not in texto:
            nuevos = dict(datos)
            _poner_punto(nuevos, _LUGAR.sub("", texto).strip(" .,!"))
            return nuevos
        return None

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision:
        if datos.get("fecha") is None:
            error = f"No entendí la fecha «{datos['fecha_dicha']}»." if datos.get("fecha_dicha") else None
            return Revision(falta="fecha", error=error)
        fecha = date.fromisoformat(datos["fecha"])
        if datos.get("mediciones"):              # la fecha es de todas; lo demás se revisa al separarlas
            try:
                validar_lluvia(fecha, 0, hoy)
            except ErrorValidacion as e:
                return Revision(falta=e.campo, error=str(e))
            return Revision()
        error = self._resolver_punto(conn, datos)
        if error:
            return Revision(falta="punto", error=error)
        if datos.get("mm") is None:
            return Revision(falta="mm")
        try:
            validar_lluvia(fecha, datos["mm"], hoy)
        except ErrorValidacion as e:
            return Revision(falta=e.campo or "mm", error=str(e))
        punto_id = UUID(datos["punto_id"]) if datos.get("punto_id") else None
        return Revision(avisos=avisos_lluvia(conn, fecha, punto_id, en_punto=bool(datos.get("punto_nuevo"))),
                        hecho=dia_de_lluvia(conn, fecha))

    @staticmethod
    def _resolver_punto(conn: psycopg.Connection, datos: dict) -> str | None:
        """Busca el lugar dicho entre los puntos del establecimiento. Devuelve por qué hay que preguntarlo, si pasa."""
        dicho = datos.get("punto_dicho")
        for k in _RESUELTO:
            datos.pop(k, None)
        if not dicho:
            return None
        propio = conn.execute("select nombre from establecimiento where id = app.establecimiento_id()").fetchone()
        if propio and clave(propio[0]) == clave(dicho):      # «en La Victoria», el establecimiento: general
            _poner_punto(datos, None)
            return None
        punto = buscar_punto(conn, dicho)
        if punto and punto.archivado:
            return f"El punto {punto.nombre} está archivado (se desarchiva en el panel)."
        if punto:
            datos.update(punto_id=str(punto.id), punto=punto.nombre)
            return None
        nombre = _nombre_nuevo(dicho)
        if len(nombre) > LARGO_MAXIMO:
            return "Ese nombre de punto es muy largo."
        datos.update(punto=nombre, punto_nuevo=True)
        return None

    def pregunta(self, datos: dict, revision: Revision) -> str:
        if revision.falta == "fecha":
            texto = "¿Qué día fue la lluvia? (por ejemplo: hoy, ayer, el martes o 2/12)"
        elif revision.falta == "punto":
            texto = "¿En qué punto fue? Si no es de un punto, decime «general»."
        else:
            cuando = f" el {formatear_fecha(date.fromisoformat(datos['fecha']))}" if datos.get("fecha") else ""
            texto = f"¿Cuántos mm llovieron{self._donde(datos)}{cuando}?"
        return f"{revision.error} {texto}" if revision.error else texto

    def confirmacion(self, datos: dict, revision: Revision) -> str:
        lineas = ([f"Lluvia: {self.resumen(datos)}."] + nota_fecha(datos) + self._notas_puntos([datos])
                  + self._nota_dia([datos], revision.hecho) + revision.avisos + [LA_CARGO])
        return "\n".join(lineas)

    def confirmacion_varios(self, cargas: list[tuple[int, dict, Revision]]) -> str | None:
        """Lo de un mismo día en varios puntos, en un solo bloque: el promedio y un renglón por punto, con el número de
        la carga. None si ya no son del mismo día o quedaron en un solo punto: entonces va cada una completa."""
        todos = [d for _, d, _ in cargas]
        if len({d["fecha"] for d in todos}) > 1 or len({self._clave_punto(d) for d in todos}) < 2:
            return None
        previo = cargas[0][2].hecho
        dia = self._asi_queda(todos, previo)
        lineas = [f"Lluvia: promedio {formatear_mm(dia.mm)} mm en {len(dia.contados)} puntos el "
                  f"{formatear_fecha(date.fromisoformat(todos[0]['fecha']))}."]
        lineas += [f"{k}. {d.get('punto') or 'General (en todos los puntos)'}: {_fmt_mm(d['mm'])} mm." for k, d, _ in cargas]
        avisos = dict.fromkeys(a for _, _, r in cargas for a in r.avisos)
        return "\n".join(lineas + nota_fecha(todos[0]) + self._notas_puntos(todos)
                         + self._otros_puntos(todos, previo) + list(avisos))

    @staticmethod
    def _clave_punto(datos: dict) -> str | None:
        """La de DiaLluvia: el id o, si el punto es nuevo, su nombre. None: general."""
        return datos.get("punto_id") or (clave(datos["punto"]) if datos.get("punto") else None)

    def _asi_queda(self, todos: list[dict], previo: DiaLluvia) -> DiaLluvia:
        return previo.con((self._clave_punto(d), d.get("punto"), Decimal(d["mm"])) for d in todos)

    def _otros_puntos(self, todos: list[dict], previo: DiaLluvia) -> list[str]:
        """Qué pasa con los puntos que no se nombraron: ya tenían mm ese día o cuentan como 0."""
        dia, dichos = self._asi_queda(todos, previo), {self._clave_punto(d) for d in todos}
        lineas = [f"{dia.contados[k]} ya tenía {formatear_mm(mm)} mm ese día."
                  for k, mm in previo.propios.items() if k not in dichos]
        if dia.sin_dato:
            lineas.append(f"{_y(dia.sin_dato)} {'queda' if len(dia.sin_dato) == 1 else 'quedan'} en 0.")
        return lineas

    def _nota_dia(self, todos: list[dict], previo: DiaLluvia) -> list[str]:
        """Con un solo punto dicho, cómo queda el día si hay otros puntos."""
        dia = self._asi_queda(todos, previo)
        if self._clave_punto(todos[0]) is None or len(dia.contados) < 2:
            return []
        return self._otros_puntos(todos, previo) + [f"Promedio del día: {formatear_mm(dia.mm)} mm."]

    @staticmethod
    def _notas_puntos(todos: list[dict]) -> list[str]:
        """Lo que hay que mirar antes del Sí: un punto que se agrega y uno que se escribió distinto."""
        nuevos = list(dict.fromkeys(d["punto"] for d in todos if d.get("punto_nuevo")))
        notas = []
        if nuevos:
            juntos = _y(nuevos)
            notas.append(f"{juntos} es un punto de lluvia nuevo: lo agrego." if len(nuevos) == 1
                         else f"{juntos} son puntos de lluvia nuevos: los agrego.")
        for d in todos:
            if d.get("punto_id") and clave(d["punto_dicho"]) != clave(d["punto"]):
                notas.append(f"Tomé «{d['punto_dicho']}» como {d['punto']}.")
        return notas

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID:
        punto_id = UUID(datos["punto_id"]) if datos.get("punto_id") else None
        if datos.get("punto_nuevo"):             # pudo crearse recién, con otra lluvia del mismo mensaje
            punto = buscar_punto(conn, datos["punto"])
            punto_id = punto.id if punto else crear_punto(conn, datos["punto"])
        return cargar_lluvia(conn, date.fromisoformat(datos["fecha"]), Decimal(datos["mm"]), hoy, punto_id)

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        anular_lluvia(conn, registro_id, motivo)

    def resumen(self, datos: dict) -> str:
        mm = f"{_fmt_mm(datos['mm'])} mm" if datos.get("mm") else "? mm"
        fecha = formatear_fecha(date.fromisoformat(datos["fecha"])) if datos.get("fecha") else "fecha sin definir"
        return f"{mm}{self._donde(datos)} el {fecha}"

    @staticmethod
    def _donde(datos: dict) -> str:
        punto = datos.get("punto") or datos.get("punto_dicho")
        return f" en {punto}" if punto else ""
