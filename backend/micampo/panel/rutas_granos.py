"""Endpoints de la cosecha y los granos (contrato: docs/api-panel.md; RF-14, RF-16, RF-30, RN-20, RN-33). Los ven y los
cargan el dueño y el encargado; los precios y el margen van solo a quien ve todo (RB-18). Las cantidades viajan en
toneladas, como se dicen, y el rinde en kg por ha."""
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import fields, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from uuid import UUID

from fastapi import APIRouter, Request

from micampo.fechas import ZONA, formatear_fecha
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import campos as op_campos
from micampo.operaciones import granos as op
from micampo.operaciones.comun import numero_legible
from micampo.operaciones.silobolsas import con_rotulo, silobolsas_vacias
from micampo.panel.datos import (fecha, fecha_requerida, numero_json, numero_texto, objeto, referencia, texto_o_nada,
                                 uuid_de)

_SIN_ACOPIO = "El acopio no existe."
_SIN_BOLSA = "La silobolsa no existe o ya está anulada."
MAX_PARTES = 20


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date]) -> None:

    @rutas.get("/granos")
    def granos(request: Request):
        with sesion(request) as (conn, _s):
            g = op.listar_granos(conn)
            return {"silobolsas": [_silobolsa(s) for s in g.silobolsas],
                    "acopios": [{"acopio": _par(a.acopio_id, a.acopio), "cultivo": _par(a.cultivo_id, a.cultivo),
                                 "toneladas": _toneladas(a.kg), "faltante": _toneladas(a.faltante),
                                 "campanas": _campanas(a.campanas)} for a in g.acopios],
                    "totales": [{"cultivo": _par(t.cultivo_id, t.cultivo), "campana": campana(t.anio), "toneladas": _toneladas(t.kg),
                                 "en_silobolsas": _toneladas(t.en_silobolsas), "en_acopios": _toneladas(t.en_acopios)}
                                for t in g.totales],
                    "sin_precio": [{"id": str(v.id), "fecha": v.fecha.isoformat(), "cultivo": v.cultivo,
                                    "toneladas": _toneladas(v.kg), "de": v.de, "comprador": v.comprador,
                                    "condicion": v.condicion} for v in g.sin_precio],
                    "lista_acopios": _acopios(conn)}

    @rutas.get("/cosechas/opciones")
    def opciones(request: Request, lote_id: str | None = None, dia: str | None = None):
        """Lo que el formulario necesita de un lote: qué grano tiene, lo ya cosechado y a dónde puede ir."""
        with sesion(request) as (conn, _s):
            lote = op_campos.obtener_lote(conn, _lote(lote_id))
            ciclo = op.ciclo_para_cosechar(conn, lote.id, fecha(dia, "dia") if dia else hoy())
            kg, rinde = op.rindes(conn, [ciclo.id]).get(ciclo.id, (Decimal(0), None))
            return {"ciclo": {"id": str(ciclo.id), "nombre": ciclo.nombre, "ha": str(ciclo.ha),
                              "cultivo": _par(ciclo.cultivo_id, ciclo.cultivo)},
                    "cosechado": _toneladas(kg), "rinde": numero_json(rinde),
                    "silobolsas": [_silobolsa(s) for s in op.listar_granos(conn, ciclo.cultivo_id).silobolsas
                                   if not s.es_de_otra(ciclo.campana_anio)],
                    "nombre_en_lote": op.nombre_para_cosecha(conn, lote.campo),
                    "nombre_en_casa": op.nombre_para_cosecha(conn, None),
                    "acopios": _acopios(conn),
                    "vacias": [{"id": str(v.id), "nombre": v.nombre, "stock": numero_json(v.stock)}
                               for v in silobolsas_vacias(conn)]}

    @rutas.get("/lotes/{lote_id}/cosecha")
    def cosecha_del_lote(request: Request, lote_id: str):
        """Cómo le fue al último ciclo cosechado del lote, o `resultado` en null si nunca se cosechó."""
        with sesion(request) as (conn, _s):
            lote = op_campos.obtener_lote(conn, uuid_de(lote_id))
            ultimo = op.ultimos_cosechados(conn, [lote.id])
            return {"resultado": _resultado(op.resultado_ciclo(conn, ultimo[0].ciclo_id)) if ultimo else None}

    @rutas.post("/cosechas", status_code=201)
    async def cosechar(request: Request):
        """Lo que salió de un lote en un día, en una o varias partes. Se cargan todas o ninguna (RNF-01)."""
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            dia = fecha_requerida(d)
            if dia > hoy():
                raise ErrorValidacion("La fecha de la cosecha no puede ser futura.", "fecha")
            lote_id = _lote(d.get("lote_id"))
            op_campos.obtener_lote(conn, lote_id)
            partes = d.get("partes")
            if not isinstance(partes, list) or not partes:
                raise ErrorValidacion("Decí cuánto salió y a dónde fue.", "partes")
            if len(partes) > MAX_PARTES:
                raise ErrorValidacion(f"No pueden ser más de {MAX_PARTES} partes.", "partes")
            ciclo = op.ciclo_para_cosechar(conn, lote_id, dia)
            if d.get("ciclo_id") is not None and referencia(d["ciclo_id"], "lote_id", "La siembra no existe.") != ciclo.id:
                raise ErrorValidacion(f"Ese día el lote tiene {ciclo.cultivo.lower()}, no lo que mostraba la pantalla. Fijate de nuevo.",
                                      "lote_id", codigo="ciclo_cambio")
            humedad = numero_texto(d.get("humedad"), "humedad", "la humedad")
            # Primero se miran todas contra lo que ya estaba: dos partes iguales del mismo pedido no son una repetida.
            cosechas = [_parte(conn, n, p, hoy(), dia, ciclo.id, humedad) for n, p in enumerate(partes)]
            cargadas = [_cargar_parte(conn, n, c) for n, c in enumerate(cosechas)]
            return {"cargas": [grano(op.obtener_movimiento(conn, op.movimiento_de_cosecha(conn, c))) for c in cargadas],
                    "resultado": _resultado(op.resultado_ciclo(conn, ciclo.id))}
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/granos/salidas", status_code=201)
    async def salida(request: Request):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            destino = None
            if d.get("tipo") == "envio":
                destino = _acopio(conn, d, "acopio_destino_id", "acopio_destino")
            datos = op.preparar_salida(
                hoy=hoy(), tipo=texto_o_nada(d.get("tipo"), "tipo", "el tipo"), fecha=fecha_requerida(d),
                toneladas=numero_texto(d.get("toneladas"), "toneladas", "la cantidad"),
                silobolsa_id=referencia(d.get("silobolsa_id"), "desde", _SIN_BOLSA),
                acopio_id=referencia(d.get("acopio_id"), "desde", _SIN_ACOPIO),
                cultivo_id=referencia(d.get("cultivo_id"), "cultivo_id", "El cultivo no existe."),
                acopio_destino_id=destino, precio=numero_texto(d.get("precio_t"), "precio", "el precio"),
                condicion=d.get("condicion"), comprador=texto_o_nada(d.get("comprador"), "comprador", "el comprador"),
                campo_id=referencia(d.get("campo_id"), "campo_id", "El campo no existe."), camiones=d.get("camiones"),
                camion=op.preparar_camion(texto_o_nada(d.get("patente"), "patente", "la patente"),
                                          texto_o_nada(d.get("carta_porte"), "carta_porte", "la carta de porte"),
                                          numero_texto(d.get("kg_brutos"), "kg_brutos", "los kilos brutos"),
                                          numero_texto(d.get("tara_kg"), "tara_kg", "la tara")),
                humedad=numero_texto(d.get("humedad"), "humedad", "la humedad"),
                motivo=texto_o_nada(d.get("motivo"), "motivo", "el motivo"), **_moneda(d))
            m = op.obtener_movimiento(conn, op.cargar_salida(conn, datos))
            # Lo que quedó en el lugar, para avisar si salió más de lo que había (RN-32).
            queda = op.existencias(conn).en(silobolsa_id=datos.silobolsa_id, acopio_id=datos.acopio_id,
                                            cultivo_id=datos.cultivo_id)
            avisos = (["Ya hay otra carga con esa carta de porte. Revisá que no sea la misma."]    # RN-08
                      if op.carta_de_porte_repetida(conn, m.id) else [])
            return {"carga": grano(m), "queda": _toneladas(queda), "avisos": avisos}
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.get("/granos/movimientos/{movimiento_id}")
    def uno(request: Request, movimiento_id: str):
        with sesion(request) as (conn, _s):
            return grano(op.obtener_movimiento(conn, uuid_de(movimiento_id)))

    @rutas.post("/granos/movimientos/{movimiento_id}/precio")
    async def precio(request: Request, movimiento_id: str):
        def operacion(conn, cuerpo):
            id_, d = uuid_de(movimiento_id), objeto(cuerpo)
            op.poner_precio(conn, id_, numero_texto(d.get("precio_t"), "precio", "el precio"), **_moneda(d))
            return grano(op.obtener_movimiento(conn, id_))
        return await con_cuerpo(request, operacion)

    @rutas.post("/granos/movimientos/{movimiento_id}/anular", status_code=204)
    async def anular(request: Request, movimiento_id: str):
        def operacion(conn, cuerpo):
            motivo = texto_o_nada(objeto(cuerpo, opcional=True).get("motivo"), "motivo", "el motivo")
            op.anular_movimiento(conn, uuid_de(movimiento_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)


def _lote(valor) -> UUID:
    lote_id = referencia(valor, "lote_id", "El lote no existe.")
    if lote_id is None:
        raise ErrorValidacion("Elegí el lote.", "lote_id")
    return lote_id


def _acopio(conn, d: dict, clave_id: str, clave_nombre: str) -> UUID | None:
    """Uno de la lista, por id, o por su nombre: si es nuevo, queda agregado."""
    if d.get(clave_id) is not None:
        return referencia(d[clave_id], clave_id, _SIN_ACOPIO)
    nombre = texto_o_nada(d.get(clave_nombre), clave_nombre, "el acopio")
    return op.acopio_por_nombre(conn, nombre) if nombre and nombre.strip() else None


def _moneda(d: dict) -> dict:
    return {"moneda": texto_o_nada(d.get("moneda"), "moneda", "la moneda"),
            "tipo_cambio": numero_texto(d.get("tipo_cambio"), "tipo_cambio", "el tipo de cambio")}


@contextmanager
def _de_la_parte(n: int):
    """Los errores de una de las partes dicen de cuál son: `partes.<n>.toneladas`."""
    try:
        yield
    except ErrorValidacion as e:
        e.campo = f"partes.{n}.{e.campo}" if e.campo and e.campo not in ("fecha", "humedad", "lote_id") else e.campo
        raise


def _parte(conn, n: int, parte, hoy: date, dia: date, ciclo_id: UUID, humedad: str | None) -> op.DatosCosecha:
    with _de_la_parte(n):
        p = objeto(parte)
        destino = texto_o_nada(p.get("destino"), "destino", "el destino")
        datos = op.preparar_cosecha(
            hoy=hoy, fecha=dia, ciclo_id=ciclo_id, destino=destino,
            toneladas=numero_texto(p.get("toneladas"), "toneladas", "la cantidad"),
            silobolsa_id=referencia(p.get("silobolsa_id"), "silobolsa", _SIN_BOLSA),
            nombre_nueva=texto_o_nada(p.get("silobolsa"), "silobolsa", "la silobolsa"),
            lote_silobolsa_id=referencia(p.get("lote_silobolsa_id"), "lote_silobolsa_id", "El lote no existe."),
            acopio_id=_acopio(conn, p, "acopio_id", "acopio") if destino == "acopio" else None,
            precio=numero_texto(p.get("precio_t"), "precio", "el precio"), condicion=p.get("condicion"),
            comprador=texto_o_nada(p.get("comprador"), "comprador", "el comprador"), humedad=humedad,
            vacia_id=referencia(p.get("vacia_id"), "vacia_id", "Esa silobolsa vacía no existe."), **_moneda(p))
        return _si_no_esta(conn, datos, p.get("repetida"))


def _si_no_esta(conn, datos: op.DatosCosecha, respuesta) -> op.DatosCosecha:
    """Los mismos kilos ya cargados no se cuentan dos veces sin preguntar. `respuesta`: "otra" la carga igual; "misma" la une
    con los kilos que esa silobolsa ya tenía."""
    if respuesta not in (None, "otra", "misma"):
        raise ErrorValidacion("Decí si es la misma o es otra.", "repetida")
    if respuesta == "otra":
        return datos
    ya = op.cosecha_parecida(conn, datos)
    if ya is None:
        if respuesta == "misma":
            raise ErrorValidacion("La que ya estaba cambió. Fijate de nuevo.", "repetida", codigo="repetida_cambio")
        return datos
    donde = f"en la {con_rotulo(ya.silobolsa)}" if ya.silobolsa else f"en {ya.acopio}" if ya.acopio else "vendidas"
    que = f"Ya hay {numero_legible(ya.kg / 1000, 3)} t {donde}, del {formatear_fecha(ya.fecha)}."
    if respuesta == "misma" and ya.armada:
        return replace(datos, silobolsa_id=ya.silobolsa_id, nombre_nueva=None, lote_silobolsa_id=None, vacia_id=None, unir=True)
    if respuesta == "misma":
        raise ErrorValidacion(f"{que} No hace falta cargarla de nuevo.", "repetida", codigo="ya_cargada")
    raise ErrorValidacion(f"{que} ¿Es la misma o es otra?", "repetida", codigo="silobolsa_ya_cargada" if ya.armada else op.REPETIDA)


def _cargar_parte(conn, n: int, datos: op.DatosCosecha) -> UUID:
    with _de_la_parte(n):
        return op.cargar_cosecha(conn, datos)


def _toneladas(kg: Decimal) -> str:
    """"120" o "85.5": sin ceros de más."""
    return f"{(kg / 1000).normalize():f}"


def _par(id_: UUID, nombre: str) -> dict:
    return {"id": str(id_), "nombre": nombre}


def campana(anio: int | None) -> str | None:
    """"2026/27", o None si no se sabe."""
    return None if anio is None else f"{anio}/{(anio + 1) % 100:02d}"


def _campanas(partes: list[op.DeCampana]) -> list[dict]:
    return [{"campana": campana(c.anio), "toneladas": _toneladas(c.kg)} for c in partes]


def _acopios(conn) -> list[dict]:
    return [_par(a.id, a.nombre) for a in op.listar_acopios(conn)]


def _silobolsa(s: op.SilobolsaConGrano) -> dict:
    return {"id": str(s.id), "nombre": s.nombre, "cultivo": _par(s.cultivo_id, s.cultivo), "fecha": s.fecha.isoformat(),
            "donde": None if s.lote is None else {"nombre": s.lote, "campo": s.campo}, "toneladas": _toneladas(s.kg),
            "faltante": _toneladas(s.faltante), "campanas": _campanas(s.campanas),
            "lotes": [{"id": None if x.lote_id is None else str(x.lote_id), "nombre": x.lote, "campo": x.campo,
                       "toneladas": _toneladas(x.kg)} for x in s.lotes]}


def grano(m: op.MovimientoCargado) -> dict:
    """Una cosecha o una salida, como va también en el historial."""
    return {
        "id": str(m.id), "tipo": m.tipo, "fecha": m.fecha.isoformat(), "cultivo": m.cultivo, "toneladas": _toneladas(m.kg),
        "que_fue": op.que_fue(m),
        "lote": None if m.lote_id is None else {"id": str(m.lote_id), "nombre": m.lote, "campo": m.campo},
        "campo": m.campo, "silobolsa": m.silobolsa, "acopio": m.acopio, "vendido": m.vendido,
        "precio_t": numero_json(m.precio_t), "precio_dicho_t": numero_json(m.precio_dicho_t),
        "precio_tipo_cambio": numero_json(m.precio_tipo_cambio), "condicion": m.condicion, "comprador": m.comprador,
        "humedad": numero_json(m.humedad_pct), "origen": m.origen,
        "creado_por": {"id": str(m.creado_por), "nombre": m.creado_por_nombre},
        "creado_en": m.creado_en.astimezone(ZONA).isoformat(timespec="seconds"), "puede_anular": m.puede_anular,
        "anulada": m.anulada, "revisar": m.revisar, "motivo": m.motivo, "camiones": m.camiones, "patente": m.patente,
        "carta_porte": m.carta_porte, "kg_brutos": numero_json(m.kg_brutos), "tara_kg": numero_json(m.tara_kg),
    }


def _usd(valor: Decimal) -> str:
    return str(valor.quantize(Decimal("0.01"), ROUND_HALF_UP))


def _resultado(r: op.ResultadoLote | None) -> dict | None:
    if r is None:
        return None
    margen = None
    if r.margen is not None:
        importes = {f.name: _usd(getattr(r.margen, f.name)) for f in fields(r.margen) if f.name != "estimado"}
        margen = {**importes, "queda_ha": _usd(r.margen_ha), "estimado": r.margen.estimado}
    return {
        "ciclo": _par(r.ciclo_id, r.ciclo), "ha": str(r.ha), "cosechado": _toneladas(r.kg), "rinde": numero_json(r.rinde),
        "vendido": _toneladas(r.vendido), "vendido_sin_precio": _toneladas(r.vendido_sin_precio),
        "alquiler": _toneladas(r.alquiler), "guardado": _toneladas(r.guardado), "ajustado": _toneladas(r.ajustado),
        "precio_promedio_t": None if r.precio_promedio_t is None else _usd(r.precio_promedio_t),
        "precio_referencia_t": numero_json(r.precio_referencia_t), "margen": margen, "faltan": r.faltan,
    }
