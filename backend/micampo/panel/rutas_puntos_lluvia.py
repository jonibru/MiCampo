"""Puntos de lluvia en el panel (contrato: docs/api-panel.md; RF-35): listar, crear, renombrar, archivar y elegir sus campos."""
from collections.abc import Callable

from fastapi import APIRouter, Request

from micampo.operaciones import ErrorValidacion
from micampo.operaciones import puntos_lluvia as op
from micampo.panel.datos import leer_ubicacion, lista_de_ids, objeto, texto_o_nada, ubicacion_json, uuid_de


def _punto(p: op.Punto) -> dict:
    return {"id": str(p.id), "nombre": p.nombre, "archivado": p.archivado, "ubicacion": ubicacion_json(p.ubicacion)}


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable) -> None:
    @rutas.get("/puntos-lluvia")
    def get_puntos(request: Request, archivados: str | None = None):
        with sesion(request) as (conn, _s):
            return {"puntos": [_punto(p) for p in op.listar_puntos(conn, archivados == "1")]}

    @rutas.post("/puntos-lluvia", status_code=201)
    async def post_punto(request: Request):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            nombre = texto_o_nada(d.get("nombre"), "nombre", "el nombre")
            return _punto(op.obtener_punto(conn, op.crear_punto(conn, nombre, leer_ubicacion(d.get("ubicacion")))))
        return await con_cuerpo(request, operacion, estado=201)

    @rutas.patch("/puntos-lluvia/{punto_id}")
    async def patch_punto(request: Request, punto_id: str):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            pid = uuid_de(punto_id)
            if "nombre" in d or "ubicacion" not in d:
                op.renombrar_punto(conn, pid, texto_o_nada(d.get("nombre"), "nombre", "el nombre"))
            if "ubicacion" in d:
                op.ubicar_punto(conn, pid, leer_ubicacion(d["ubicacion"]))
            return _punto(op.obtener_punto(conn, pid))
        return await con_cuerpo(request, operacion)

    @rutas.put("/puntos-lluvia/{punto_id}/campos")
    async def put_campos(request: Request, punto_id: str):
        def operacion(conn, cuerpo):
            campos = lista_de_ids(objeto(cuerpo).get("campos"), "campos", "Uno de los campos no existe o está archivado.")
            if campos is None:
                raise ErrorValidacion("Faltan los campos.", "campos")
            op.fijar_campos(conn, uuid_de(punto_id), campos)
            return _punto(op.obtener_punto(conn, uuid_de(punto_id)))
        return await con_cuerpo(request, operacion)

    def archivar(archivado: bool):
        async def endpoint(request: Request, punto_id: str):
            def operacion(conn, _cuerpo):
                op.archivar_punto(conn, uuid_de(punto_id), archivado)
                return _punto(op.obtener_punto(conn, uuid_de(punto_id)))
            return await con_cuerpo(request, operacion)
        return endpoint

    rutas.add_api_route("/puntos-lluvia/{punto_id}/archivar", archivar(True), methods=["POST"])
    rutas.add_api_route("/puntos-lluvia/{punto_id}/desarchivar", archivar(False), methods=["POST"])
