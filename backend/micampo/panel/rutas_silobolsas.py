"""Endpoints de las silobolsas (contrato: docs/api-panel.md; RN-33, RF-43). No llevan importes: las ven y las cargan el
dueño y el encargado (RB-18). Las cantidades viajan en toneladas, como se dicen."""
from collections.abc import Callable
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Request

from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion
from micampo.operaciones import silobolsas as op
from micampo.operaciones.granos import listar_granos
from micampo.panel.datos import fecha_requerida, numero_texto, objeto, referencia, texto_o_nada, uuid_de
from micampo.panel.rutas_granos import campana


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date]) -> None:

    @rutas.get("/silobolsas")
    def listar(request: Request):
        with sesion(request) as (conn, _s):
            lista = op.listar_silobolsas(conn)
            granos = listar_granos(conn)
            return {"nombre_sugerido": op.nombre_sugerido(conn),
                    "totales": [{"cultivo": {"id": str(t.cultivo_id), "nombre": t.cultivo}, "campana": campana(t.anio),
                                 "toneladas": _toneladas(t.en_silobolsas), "silobolsas": t.silobolsas,
                                 "ids": [str(s.id) for s in granos.silobolsas if s.cultivo_id == t.cultivo_id
                                         and any(c.anio == t.anio for c in s.campanas)]}
                                for t in granos.totales if t.silobolsas],
                    "silobolsas": [_silobolsa(s) for s in lista]}

    @rutas.get("/silobolsas/{silobolsa_id}")
    def una(request: Request, silobolsa_id: str):
        with sesion(request) as (conn, _s):
            return _silobolsa(op.obtener_silobolsa(conn, uuid_de(silobolsa_id)))

    @rutas.post("/silobolsas", status_code=201)
    async def guardar(request: Request):
        def operacion(conn, cuerpo):
            return _silobolsa(op.obtener_silobolsa(conn, op.cargar_silobolsa(conn, _datos(cuerpo, hoy()))))
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.post("/silobolsas/{silobolsa_id}/anular", status_code=204)
    async def anular(request: Request, silobolsa_id: str):
        def operacion(conn, cuerpo):
            motivo = objeto(cuerpo, opcional=True).get("motivo")
            if motivo is not None and not isinstance(motivo, str):
                raise ErrorValidacion("El motivo tiene que ser un texto.", "motivo")
            op.anular_silobolsa(conn, uuid_de(silobolsa_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)


def _datos(cuerpo, hoy: date) -> op.DatosSilobolsa:
    d = objeto(cuerpo)
    return op.preparar_silobolsa(
        hoy=hoy, fecha=fecha_requerida(d), nombre=texto_o_nada(d.get("nombre"), "nombre", "el nombre"),
        lote_id=referencia(d.get("lote_id"), "lote_id", "El lote no existe."),
        cultivo_id=referencia(d.get("cultivo_id"), "cultivo_id", "El cultivo no existe."),
        toneladas=numero_texto(d.get("toneladas"), "toneladas", "la cantidad"),
        variedad=texto_o_nada(d.get("variedad"), "variedad", "la variedad"),
        humedad=numero_texto(d.get("humedad"), "humedad", "la humedad"),
        lote_origen_id=referencia(d.get("lote_origen_id"), "lote_origen_id", "El lote no existe."),
        vacia_id=referencia(d.get("vacia_id"), "vacia_id", "Esa silobolsa vacía no existe."))


def _toneladas(kg: Decimal) -> str:
    """"120" o "85.5": sin ceros de más."""
    return f"{(kg / 1000).normalize():f}"


def _lote(id_, nombre: str | None, campo: str | None) -> dict | None:
    return None if id_ is None else {"id": str(id_), "nombre": nombre, "campo": campo}


def _silobolsa(s: op.SilobolsaCargada) -> dict:
    return {
        "id": str(s.id),
        "nombre": s.nombre,
        "fecha": s.fecha.isoformat(),
        "lote": _lote(s.lote_id, s.lote, s.campo),
        "cultivo": {"id": str(s.cultivo_id), "nombre": s.cultivo},
        "toneladas": _toneladas(s.kg),
        "variedad": s.variedad,
        "humedad": None if s.humedad_pct is None else str(s.humedad_pct),
        "lote_origen": _lote(s.lote_origen_id, s.lote_origen, s.campo_origen),
        "vacia": None if s.vacia_id is None else {"id": str(s.vacia_id), "nombre": s.vacia},
        "origen": s.origen,
        "creado_por": {"id": str(s.creado_por), "nombre": s.creado_por_nombre},
        "creado_en": s.creado_en.astimezone(ZONA).isoformat(timespec="seconds"),
        "puede_anular": s.puede_anular,
    }
