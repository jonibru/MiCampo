"""El pronóstico de un campo para hoy y los dos días siguientes (contrato: docs/api-panel.md; pedido del 30/12/2026). Lo ven
el dueño y el encargado: no lleva importes (RB-18). El punto sale de la ubicación propia o heredada del campo, dentro
de su establecimiento. El pedido solo identifica el campo."""
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Request

from micampo.operaciones.campos import obtener_campo
from micampo.panel.datos import numero_json, uuid_de
from micampo.pronostico import AVISO, FUENTE, Dia, PronosticoNoDisponible


def instalar(rutas: APIRouter, sesion: Callable, hoy: Callable[[], date], pedir_tiempo: Callable) -> None:

    @rutas.get("/campos/{campo_id}/pronostico")
    def pronostico(request: Request, campo_id: str):
        """El pronóstico se pide con la transacción ya cerrada."""
        with sesion(request) as (conn, s):
            campo = obtener_campo(conn, uuid_de(campo_id))
        ubicacion = campo.ubicacion_efectiva
        if ubicacion is None:
            return {"estado": "sin_ubicacion"}
        try:
            t = pedir_tiempo(s.usuario, ubicacion, viejo=True)
        except PronosticoNoDisponible:
            return {"estado": "no_disponible"}
        return {"estado": "listo", "campo": {"id": str(campo.id), "nombre": campo.nombre},
                "actualizado_en": t.actualizado_en.isoformat(timespec="seconds"), "desactualizado": t.desactualizado,
                "dias": [_dia(d) for d in t.dias if d.fecha >= hoy()], "fuente": FUENTE, "aviso": AVISO}


def _entero(valor: float | None) -> int | None:
    return None if valor is None else round(valor)


def _dia(d: Dia) -> dict:
    """Lo que no vino va en null, nunca en 0."""
    return {"fecha": d.fecha.isoformat(), "lluvia_mm": None if d.lluvia is None else numero_json(Decimal(f"{d.lluvia:.1f}")),
            "prob_lluvia": _entero(d.prob_lluvia), "viento_max_kmh": _entero(d.viento_max), "rafaga_max_kmh": _entero(d.rafaga_max),
            "viento_direccion": d.viento_direccion, "temp_min_c": _entero(d.temp_min), "temp_max_c": _entero(d.temp_max)}
