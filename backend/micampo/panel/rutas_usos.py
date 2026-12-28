"""Uso de silobolsas, repuestos y otros para el panel (contrato: docs/api-panel.md; RF-19, RN-09, RN-32, RB-18).

Usa las mismas operaciones y validaciones que el bot (micampo.operaciones.usos). No lleva importes: el costo queda
guardado en el movimiento, pero no se muestra acá.
"""
from collections.abc import Callable
from datetime import date, timedelta
from uuid import UUID

from fastapi import APIRouter, Request

from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones import usos as op
from micampo.panel.datos import (fecha as _fecha, fecha_requerida, numero_json, numero_texto, objeto, referencia,
                                 uuid_de)

DIAS_POR_DEFECTO = 30


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date]) -> None:

    @rutas.get("/usos")
    def listar(request: Request, desde: str | None = None, hasta: str | None = None):
        with sesion(request) as (conn, _s):
            h = _fecha(hasta, "hasta") if hasta else hoy()
            d = _fecha(desde, "desde") if desde else max(h, date(1, 1, 31)) - timedelta(days=DIAS_POR_DEFECTO)
            if d > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            return {"desde": d.isoformat(), "hasta": h.isoformat(),
                    "usos": [cuerpo_de_uso(u) for u in op.listar_usos(conn, d, h)]}

    @rutas.post("/usos", status_code=201)
    async def guardar(request: Request):
        def operacion(conn, cuerpo):
            uso = _como_dato(op.cargar_uso, conn, _datos(objeto(cuerpo), hoy()))
            return cuerpo_de_uso(op.obtener_uso(conn, uso))
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/usos/{uso_id}/anular", status_code=204)
    async def anular(request: Request, uso_id: str):
        def operacion(conn, cuerpo):
            motivo = objeto(cuerpo, opcional=True).get("motivo")
            if motivo is not None and not isinstance(motivo, str):
                raise ErrorValidacion("El motivo tiene que ser un texto.", "motivo")
            op.anular_uso(conn, uuid_de(uso_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)


def _como_dato(f, *args):
    """El producto del cuerpo que no existe es un dato inválido: 422, no 404."""
    try:
        return f(*args)
    except NoExiste as e:
        raise ErrorValidacion(str(e), e.campo) from None


def _datos(cuerpo: dict, hoy: date) -> op.DatosUso:
    producto: UUID | None = referencia(cuerpo.get("producto_id"), "producto_id", "El producto no existe.")
    return op.preparar_uso(hoy=hoy, fecha=fecha_requerida(cuerpo), producto_id=producto,
                           cantidad=numero_texto(cuerpo.get("cantidad"), "cantidad", "la cantidad"))


def cuerpo_de_uso(u: op.UsoCargado) -> dict:
    return {"id": str(u.id), "fecha": u.fecha.isoformat(),
            "producto": {"id": str(u.producto_id), "nombre": u.producto, "categoria": u.categoria, "unidad": u.unidad,
                         "modelo": u.modelo, "rodado": u.rodado},
            "cantidad": numero_json(u.cantidad), "stock": numero_json(u.stock), "aviso": u.aviso,
            "origen": u.origen, "creado_por": {"id": str(u.creado_por), "nombre": u.creado_por_nombre},
            "creado_en": u.creado_en.astimezone(ZONA).isoformat(timespec="seconds"), "puede_anular": u.puede_anular,
            "silobolsa": None if u.silobolsa_id is None else {"id": str(u.silobolsa_id), "nombre": u.silobolsa}}
