"""El pronóstico de un campo o de una zona de lluvia para hoy y los dos días siguientes, por día y cada 3 horas (contrato:
docs/api-panel.md; RF-35, pedidos del 30/12/2026). Lo ven el dueño y el encargado: no lleva importes (RB-18). El punto sale
de la ubicación de la zona, o de la propia o heredada del campo, dentro de su establecimiento."""
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Request

from micampo.fechas import fecha_local
from micampo.operaciones.campos import obtener_campo
from micampo.operaciones.puntos_lluvia import obtener_punto
from micampo.operaciones.ubicacion import Ubicacion
from micampo.operaciones.ventana import DELTA_T, delta_t_de
from micampo.panel.datos import numero_json, uuid_de
from micampo.pronostico import AVISO, FUENTE, Dia, Franja, Momento, PronosticoNoDisponible, franjas


def instalar(rutas: APIRouter, sesion: Callable, reloj: Callable[[], datetime], pedir_tiempo: Callable) -> None:

    def responder(usuario: UUID, de_que: dict, ubicacion: Ubicacion | None) -> dict:
        """Se llama con la transacción ya cerrada: el pronóstico puede tardar."""
        if ubicacion is None:
            return {"estado": "sin_ubicacion"}
        try:
            t = pedir_tiempo(usuario, ubicacion, viejo=True)
        except PronosticoNoDisponible:
            return {"estado": "no_disponible"}
        ahora = reloj()
        dias = [d for d in t.dias if d.fecha >= fecha_local(ahora)]
        fechas = {d.fecha for d in dias}
        return {"estado": "listo", **de_que,
                "actualizado_en": t.actualizado_en.isoformat(timespec="seconds"), "desactualizado": t.desactualizado,
                "dias": [_dia(d, [m for m in t.momentos if fecha_local(m.hora) == d.fecha]) for d in dias],
                "horas": [_hora(m) for m in t.momentos if fecha_local(m.hora) in fechas],
                "franjas": [_franja(f) for f in franjas(t, ahora)],
                "delta_t_limites": dict(zip(("minimo", "bueno_hasta", "maximo"), DELTA_T)), "fuente": FUENTE, "aviso": AVISO}

    @rutas.get("/campos/{campo_id}/pronostico")
    def pronostico(request: Request, campo_id: str):
        with sesion(request) as (conn, s):
            campo = obtener_campo(conn, uuid_de(campo_id))
        return responder(s.usuario, {"campo": {"id": str(campo.id), "nombre": campo.nombre}}, campo.ubicacion_efectiva)

    @rutas.get("/puntos-lluvia/{punto_id}/pronostico")
    def pronostico_de_zona(request: Request, punto_id: str):
        """También el de una archivada: su ubicación sigue valiendo para los campos que la tengan asignada."""
        with sesion(request) as (conn, s):
            zona = obtener_punto(conn, uuid_de(punto_id))
        return responder(s.usuario, {"zona": {"id": str(zona.id), "nombre": zona.nombre}}, zona.ubicacion)


def _entero(valor: float | None) -> int | None:
    return None if valor is None else round(valor)


def _un_decimal(valor: float | None) -> str | None:
    return None if valor is None else numero_json(Decimal(f"{valor:.1f}"))


def _datos(d: Dia | Franja) -> dict:
    """Lo que no vino va en null, nunca en 0."""
    return {"lluvia_mm": _un_decimal(d.lluvia),
            "prob_lluvia": _entero(d.prob_lluvia), "viento_max_kmh": _entero(d.viento_max), "rafaga_max_kmh": _entero(d.rafaga_max),
            "viento_direccion": d.viento_direccion, "temp_min_c": _entero(d.temp_min), "temp_max_c": _entero(d.temp_max),
            "cielo": d.cielo}


def _hora(m: Momento) -> dict:
    """Para el gráfico del día: van también las horas de hoy que ya pasaron."""
    return {"hora": m.hora.isoformat(), "temp_c": _entero(m.temperatura), "prob_lluvia": _entero(m.prob_lluvia), "lluvia_mm": _un_decimal(m.lluvia),
            "viento_kmh": _entero(m.viento)}


def _extremos(valores: list[float | None]) -> tuple[int | None, int | None]:
    """El menor y el mayor de las horas. Si a una le falta el dato, no se saben."""
    if not valores or None in valores:
        return None, None
    return _entero(min(valores)), _entero(max(valores))


def _dia(d: Dia, horas: list[Momento]) -> dict:
    humedad_min, humedad_max = _extremos([m.humedad for m in horas])
    return {"fecha": d.fecha.isoformat(), **_datos(d), "viento_min_kmh": _extremos([m.viento for m in horas])[0],
            "humedad_min": humedad_min, "humedad_max": humedad_max, "cielo_noche": d.cielo_noche, "horas_sol": d.horas_sol}


def _franja(f: Franja) -> dict:
    menor, mayor, estado = delta_t_de(f.horas)
    return {"desde": f.desde.isoformat(), "hasta": f.hasta.isoformat(), **_datos(f), "humedad_min": _entero(f.humedad_min),
            "humedad_max": _entero(f.humedad_max), "delta_t_min": _un_decimal(menor), "delta_t_max": _un_decimal(mayor),
            "delta_t_estado": estado}
