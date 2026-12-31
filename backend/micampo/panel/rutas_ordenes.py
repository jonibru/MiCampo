"""Endpoints de las órdenes para el plaguero (contrato: docs/api-panel.md; mejoras de diciembre, punto B). No llevan
importes: las ven, las arman y las marcan como hechas el dueño y el encargado (RB-18). Solo al abrir una se dice con cuántos
kilos se paga, a quien ve márgenes (24/12/2026). El tanque y el caldo de cada equipo van con los valores de referencia
(rutas_labores.py)."""
from collections.abc import Callable
from datetime import date, datetime

from fastapi import APIRouter, Request, Response

from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import ordenes as op
from micampo.operaciones.orden_pdf import generar_pdf, nombre_archivo
from micampo.operaciones.proyecciones import para_pagar
from micampo.operaciones.tachadas import resumen
from micampo.operaciones.ventana import MEDIR, SIN_LLUVIA, DiaVentana, alcance, calcular
from micampo.panel.datos import fecha, numero_json, numero_texto, objeto, referencia, uuid_de
from micampo.panel.rutas_labores import como_dato_invalido, costo_dicho, revision_json
from micampo.panel.rutas_proyecciones import para_pagar_json
from micampo.pronostico import AVISO, FUENTE, PronosticoNoDisponible


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date],
             pedir_tiempo: Callable, reloj: Callable[[], datetime]) -> None:

    @rutas.get("/ordenes")
    def listar(request: Request):
        with sesion(request) as (conn, _s):
            return {"ordenes": [_orden(o) for o in op.listar_ordenes(conn)]}

    @rutas.get("/ordenes/{orden_id}")
    def una(request: Request, orden_id: str):
        with sesion(request) as (conn, _s):
            o = op.obtener_orden(conn, uuid_de(orden_id))
            return {**_orden(o), "para_pagar": para_pagar_json(para_pagar(conn, o, hoy()))}

    @rutas.get("/ordenes/{orden_id}/ventana")
    def ventana(request: Request, orden_id: str):
        """Los tramos para aplicarla. El pronóstico se pide con la transacción ya cerrada."""
        with sesion(request) as (conn, s):
            o = op.obtener_orden(conn, uuid_de(orden_id))
            ubicacion = op.ubicacion_de(conn, o)
        if o.estado == "hecha" or o.equipo != "mosquito":     # los límites son los del mosquito
            return {"estado": "no_corresponde"}
        if ubicacion is None:
            return {"estado": "sin_ubicacion"}
        try:
            tiempo, ahora = pedir_tiempo(s.usuario, ubicacion), reloj()
        except PronosticoNoDisponible:
            return {"estado": "no_disponible"}
        dias = calcular(tiempo, ahora)
        nota = [SIN_LLUVIA if any(d.tramos for d in dias) else None, alcance(tiempo, ahora), MEDIR]
        # «lista» era la respuesta de antes, con un rato de día y uno de noche: un panel abierto de esa versión no muestra esta.
        return {"estado": "tramos", "dias": [_dia_ventana(d) for d in dias],
                "nota": " ".join(n for n in nota if n), "actualizado_en": tiempo.actualizado_en.isoformat(timespec="seconds"), "fuente": FUENTE, "aviso": AVISO}

    @rutas.get("/ordenes/{orden_id}/pdf")
    def pdf(request: Request, orden_id: str):
        with sesion(request) as (conn, _s):
            o = op.obtener_orden(conn, uuid_de(orden_id))
        return Response(generar_pdf(o), media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo(o)}"', "Cache-Control": "no-store"})

    @rutas.post("/ordenes", status_code=201)
    async def guardar(request: Request):
        def operacion(conn, cuerpo):
            datos = _datos(objeto(cuerpo), hoy())
            return _orden(op.obtener_orden(conn, como_dato_invalido(lambda: op.cargar_orden(conn, datos))))
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/ordenes/{orden_id}/hecha/revisar")
    async def revisar(request: Request, orden_id: str):
        def operacion(conn, cuerpo):
            return revision_json(op.revisar_hecha(conn, uuid_de(orden_id), hoy(), **_cambios(cuerpo)), {})
        return await con_cuerpo(request, operacion)

    @rutas.post("/ordenes/{orden_id}/hecha", status_code=201)
    async def hecha(request: Request, orden_id: str):
        def operacion(conn, cuerpo):
            r = op.hacer_orden(conn, uuid_de(orden_id), hoy(), **_cambios(cuerpo))
            return {**_orden(op.obtener_orden(conn, uuid_de(orden_id))), "avisos": r.avisos}
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/ordenes/{orden_id}/anular", status_code=204)
    async def anular(request: Request, orden_id: str):
        def operacion(conn, cuerpo):
            motivo = objeto(cuerpo, opcional=True).get("motivo")
            if motivo is not None and not isinstance(motivo, str):
                raise ErrorValidacion("El motivo tiene que ser un texto.", "motivo")
            op.anular_orden(conn, uuid_de(orden_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)


def _lista(valor) -> list[dict]:
    if valor is not None and not isinstance(valor, list):
        raise ErrorValidacion("Los productos tienen que ir en una lista.", "insumos")
    return [objeto(i) for i in valor or []]


def _producto(i: dict, n: int):
    return referencia(i.get("producto_id"), f"insumos.{n}.producto_id", "El producto no existe.")


def _datos(d: dict, hoy: date) -> op.DatosOrden:
    insumos = [op.preparar_insumo(
        n, _producto(i, n), referencia(i.get("catalogo_id"), f"insumos.{n}.catalogo_id", "El producto no está en el catálogo."),
        numero_texto(i.get("dosis_ha"), f"insumos.{n}.dosis_ha", "la dosis por ha"),
        por_tachada=numero_texto(i.get("por_tachada"), f"insumos.{n}.por_tachada", "lo que va en cada tachada"))
        for n, i in enumerate(_lista(d.get("insumos")))]
    tachadas = d.get("tachadas")
    if tachadas is not None and not isinstance(tachadas, list):
        raise ErrorValidacion("Las tachadas tienen que ir en una lista.", "tachadas")
    return op.preparar_orden(
        hoy=hoy, lote_id=referencia(d.get("lote_id"), "lote_id", "El lote no existe."),
        ha=numero_texto(d.get("ha"), "ha", "las ha"), equipo=d.get("equipo"),
        tanque=numero_texto(d.get("tanque"), "tanque", "el tanque"), caldo=numero_texto(d.get("caldo"), "caldo", "el caldo"),
        insumos=insumos, tachadas=[
            (numero_texto(t.get("cantidad"), f"tachadas.{n}.cantidad", "la cantidad de tachadas"),
             numero_texto(t.get("ha"), f"tachadas.{n}.ha", "las ha de la tachada"))
            for n, t in enumerate(objeto(t) for t in tachadas or [])])


def _cambios(cuerpo) -> dict:
    """Lo que pasó distinto de la orden: la fecha (hoy, si no va), las ha, las dosis y lo que costó el servicio."""
    d = objeto(cuerpo, opcional=True)
    moneda, precio_ha, costo = costo_dicho(d)
    return {"fecha": fecha(d["fecha"], "fecha") if d.get("fecha") is not None else None,
            "ha": numero_texto(d.get("ha"), "ha", "las ha"),
            "dosis": {_producto(i, n): numero_texto(i.get("dosis_ha"), f"insumos.{n}.dosis_ha", "la dosis por ha")
                      for n, i in enumerate(_lista(d.get("insumos")))},
            "moneda": moneda, "precio_ha": precio_ha, "costo": costo}


def _dia_ventana(d: DiaVentana) -> dict:
    return {"fecha": d.fecha.isoformat(), "nombre": d.nombre, "motivo": d.motivo, "tramos": [
        {"horario": t.horario, "desde": t.desde.isoformat(), "hasta": t.hasta.isoformat(), "de_noche": t.de_noche,
         "con_cuidado": bool(t.avisos), "avisos": list(t.avisos), "resumen": t.resumen} for t in d.tramos]}


def _orden(o: op.OrdenCargada) -> dict:
    t = o.tachadas
    filas = [(i.producto, i.unidad, i.dosis_ha, i, f) for i, f in zip(o.insumos, t.productos)]
    if t.agua:
        filas.append(("Agua", "l", t.agua_ha, None, t.agua))
    return {
        "id": str(o.id),
        "numero": o.numero,
        "nombre": o.nombre,
        "fecha": o.fecha.isoformat(),
        "lote": {"id": str(o.lote_id), "nombre": o.lote, "campo": o.campo},
        "ha": numero_json(o.ha),
        "equipo": {"codigo": o.equipo, "nombre": op.NOMBRE_EQUIPO[o.equipo]},
        "tanque": numero_json(o.tanque_l),
        "caldo": numero_json(t.caldo_ha),
        "estado": o.estado,
        "labor": {"id": str(o.labor_id), "fecha": o.labor_fecha.isoformat()} if o.labor_id else None,
        "insumos": [{"producto": {"id": str(i.producto_id), "nombre": i.producto, "unidad": i.unidad},
                     "dosis_ha": numero_json(i.dosis_ha), "por_tachada": numero_json(i.por_tachada)} for i in o.insumos],
        # `llenas`, `ha_llena`, `ha_ultima`, `llena` y `ultima` son de antes de las tachadas por ha (31/12/2026): los usa un panel
        # que quedó abierto de esa versión.
        "tachadas": {
            "resumen": resumen(t), "dichas": t.dichas, "con_agua": t.agua is not None,
            "grupos": [{"cantidad": n, "ha": numero_json(ha)} for n, ha in t.grupos], "llenas": t.llenas, "ha_llena": numero_json(t.ha_llena),
            "ha_ultima": numero_json(t.ha_ultima),
            "filas": [{"nombre": nombre, "unidad": unidad, "dosis_ha": numero_json(dosis),
                       "por_tachada": numero_json(i and i.por_tachada), "envases": i and i.envases,
                       "partes": [numero_json(p) for p in f.partes], "llena": numero_json(f.llena),
                       "ultima": numero_json(f.ultima), "total": numero_json(f.total)} for nombre, unidad, dosis, i, f in filas]},
        "texto_whatsapp": op.texto_whatsapp(o),
        "origen": o.origen,
        "creado_por": {"id": str(o.creado_por), "nombre": o.creado_por_nombre},
        "creado_en": o.creado_en.astimezone(ZONA).isoformat(timespec="seconds"),
        "puede_anular": o.puede_anular,
    }
