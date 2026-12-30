"""Endpoints del panel para labores y lo que necesitan: configuración, campos y lotes, valores de referencia y
productos (contrato: docs/api-panel.md; RF-01, RF-03, RF-08 a RF-10, RF-27, RF-34, RF-37, RB-18).

Usan las mismas operaciones que el bot (micampo.operaciones). Los importes se omiten para quien no ve costos: eso
ya viene resuelto de las operaciones (None) y acá no se agrega la clave.
"""
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Request

from micampo.fechas import ZONA
from micampo.operaciones import ErrorValidacion, NoExiste
from micampo.operaciones import campos as op_campos
from micampo.operaciones import labores as op_labores
from micampo.operaciones import ordenes as op_ordenes
from micampo.operaciones import productos as op_productos
from micampo.operaciones import valores as op_valores
from micampo.operaciones.comun import ve_costos
from micampo.operaciones.iva import fijar_muestra_iva
from micampo.panel.datos import (booleano, fecha, fecha_requerida, iva_json, lista_de_ids, numero_json, numero_texto, objeto, referencia,
                                 texto_o_nada, uuid_de)

DIAS_POR_DEFECTO = 30


def _texto(valor) -> str | None:
    return None if valor is None else str(valor)


def instalar(rutas: APIRouter, sesion: Callable, con_cuerpo: Callable, hoy: Callable[[], date]) -> None:

    # Configuración (RN-11) ------------------------------------------------------------------------------------------

    def configuracion(conn) -> dict:
        return {
            "equipos_pulverizacion": op_valores.equipos_propios(conn),
            "cultivos": [{"id": str(c.id), "codigo": c.codigo, "nombre": c.nombre}
                         for c in op_valores.listar_cultivos(conn)],
            "tipos_labor": [{"id": str(t.id), "codigo": t.codigo, "nombre": t.nombre, "equipo": t.equipo,
                             "costeo": t.costeo} for t in op_valores.listar_tipos_labor(conn)],
        }

    @rutas.get("/configuracion")
    def get_configuracion(request: Request):
        with sesion(request) as (conn, _s):
            return configuracion(conn)

    @rutas.put("/configuracion/equipos")
    async def put_equipos(request: Request):
        def operacion(conn, cuerpo):
            op_valores.fijar_equipos_propios(conn, objeto(cuerpo).get("equipos"))
            return configuracion(conn)
        return await con_cuerpo(request, operacion)

    @rutas.put("/configuracion/iva")
    async def put_iva(request: Request):
        def operacion(conn, cuerpo):
            return {"muestra_iva": fijar_muestra_iva(conn, objeto(cuerpo).get("muestra_iva"))}
        return await con_cuerpo(request, operacion)

    # Campos y lotes (RF-01) ----------------------------------------------------------------------------------------

    @rutas.get("/campos")
    def get_campos(request: Request, archivados: str | None = None):
        with sesion(request) as (conn, _s):
            return {"campos": [_campo(c) for c in op_campos.listar_campos(conn, archivados == "1")]}

    def archivar(archivado: bool):
        async def endpoint(request: Request, campo_id: str):
            def operacion(conn, _cuerpo):
                op_campos.archivar_campo(conn, uuid_de(campo_id), archivado)
                return _campo(op_campos.obtener_campo(conn, uuid_de(campo_id)))
            return await con_cuerpo(request, operacion)
        return endpoint

    rutas.add_api_route("/campos/{campo_id}/archivar", archivar(True), methods=["POST"])
    rutas.add_api_route("/campos/{campo_id}/desarchivar", archivar(False), methods=["POST"])

    @rutas.post("/campos", status_code=201)
    async def post_campo(request: Request):
        def operacion(conn, cuerpo):
            nombre = texto_o_nada(objeto(cuerpo).get("nombre"), "nombre", "el nombre")
            return _campo(op_campos.obtener_campo(conn, op_campos.crear_campo(conn, nombre)))
        return await con_cuerpo(request, operacion, estado=201)

    @rutas.patch("/campos/{campo_id}")
    async def patch_campo(request: Request, campo_id: str):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            if "nombre" in d or "ubicacion" not in d:
                op_campos.renombrar_campo(conn, uuid_de(campo_id), texto_o_nada(d.get("nombre"), "nombre", "el nombre"))
            if "ubicacion" in d:
                op_campos.ubicar_campo(conn, uuid_de(campo_id), _ubicacion(d["ubicacion"]))
            return _campo(op_campos.obtener_campo(conn, uuid_de(campo_id)))
        return await con_cuerpo(request, operacion)

    @rutas.delete("/campos/{campo_id}", status_code=204)
    async def delete_campo(request: Request, campo_id: str):
        def operacion(conn, _cuerpo):
            op_campos.borrar_campo(conn, uuid_de(campo_id))
        return await con_cuerpo(request, operacion, estado=204)

    @rutas.post("/lotes", status_code=201)
    async def post_lote(request: Request):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            campo_id = referencia(d.get("campo_id"), "campo_id", "El campo no existe.")
            if campo_id is None:
                raise ErrorValidacion("Falta el campo.", "campo_id")
            try:
                lote_id = op_campos.crear_lote(
                    conn, campo_id, texto_o_nada(d.get("nombre"), "nombre", "el nombre"),
                    numero_texto(d.get("ha_limpias"), "ha_limpias", "las ha"),
                    numero_texto(d.get("ha_monte"), "ha_monte", "las ha"))
            except NoExiste as e:                # el campo del cuerpo: es un dato inválido, no una ruta
                raise ErrorValidacion(str(e), "campo_id") from None
            return _lote(op_campos.obtener_lote(conn, lote_id))
        return await con_cuerpo(request, operacion, estado=201)

    @rutas.patch("/lotes/{lote_id}")
    async def patch_lote(request: Request, lote_id: str):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            op_campos.editar_lote(conn, uuid_de(lote_id),
                                  texto_o_nada(d.get("nombre"), "nombre", "el nombre"),
                                  numero_texto(d.get("ha_limpias"), "ha_limpias", "las ha"),
                                  numero_texto(d.get("ha_monte"), "ha_monte", "las ha"),
                                  lista_de_ids(d.get("zonas_lluvia"), "zonas_lluvia", "Esa zona de lluvia no existe."))
            return _lote(op_campos.obtener_lote(conn, uuid_de(lote_id)))
        return await con_cuerpo(request, operacion)

    @rutas.delete("/lotes/{lote_id}", status_code=204)
    async def delete_lote(request: Request, lote_id: str):
        def operacion(conn, _cuerpo):
            op_campos.borrar_lote(conn, uuid_de(lote_id))
        return await con_cuerpo(request, operacion, estado=204)

    @rutas.post("/lotes/{lote_id}/cerrar")
    async def cerrar_lote(request: Request, lote_id: str):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            lote = uuid_de(lote_id)
            op_campos.obtener_lote(conn, lote)   # 404 antes que los errores de la fecha
            op_labores.cerrar_lote(conn, lote, fecha_requerida(d), hoy())
            return _lote(op_campos.obtener_lote(conn, lote))
        return await con_cuerpo(request, operacion)

    # Valores de referencia (RF-37, RN-29) -------------------------------------------------------------------------

    def valores(conn) -> dict:
        v = op_valores.valores_vigentes(conn, hoy())
        return {
            "servicios": [{"tipo_labor": {"codigo": t.codigo, "nombre": t.nombre}, **_vigente(x)}
                          for t, x in v.servicios],
            "equipos": _equipos(op_ordenes.equipos(conn)),
        }

    @rutas.get("/valores-referencia")
    def get_valores(request: Request):
        with sesion(request) as (conn, _s):
            return valores(conn)

    @rutas.post("/valores-referencia")
    async def post_valores(request: Request):
        def operacion(conn, cuerpo):
            lista = objeto(cuerpo).get("valores")
            if lista is not None and not isinstance(lista, list):
                raise ErrorValidacion("Los valores tienen que ir en una lista.", "valores")
            nuevos = []
            for n, v in enumerate(lista or []):
                v = objeto(v)
                nuevos.append(op_valores.ValorNuevo(
                    v.get("concepto"), numero_texto(v.get("valor"), f"valores.{n}.valor", "el valor"),
                    v.get("tipo_labor"), v.get("moneda")))
            equipos = objeto(cuerpo).get("equipos")
            if equipos is not None and not isinstance(equipos, list):
                raise ErrorValidacion("Los equipos tienen que ir en una lista.", "equipos")
            if nuevos or not equipos:            # sin nada para guardar, el error de siempre
                op_valores.cargar_valores(conn, nuevos)
            for n, e in enumerate(equipos or []):
                e = objeto(e)
                op_ordenes.guardar_equipo(
                    conn, e.get("equipo"), numero_texto(e.get("tanque"), f"equipos.{n}.tanque", "el tanque"),
                    numero_texto(e.get("caldo"), f"equipos.{n}.caldo", "el caldo"), prefijo=f"equipos.{n}.")
            return valores(conn)
        return await con_cuerpo(request, operacion)

    # Productos (RF-03, RN-30) --------------------------------------------------------------------------------------

    @rutas.get("/productos")
    def get_productos(request: Request):
        with sesion(request) as (conn, _s):
            return {"productos": [{**_encontrado(e), "stock": _texto(stock)}
                                  for e, stock in op_productos.listar_productos(conn)]}

    @rutas.get("/productos/buscar")
    def buscar(request: Request, texto: str | None = None, categoria: str | None = None, para: str | None = None):
        with sesion(request) as (conn, _s):
            return {"resultados": [_encontrado(e) for e in op_productos.buscar_productos(conn, texto, categoria,
                                                                                        _para(para))]}

    @rutas.get("/productos/para-elegir")
    def para_elegir(request: Request, para: str | None = None):
        with sesion(request) as (conn, _s):
            return {"productos": [_encontrado(e) for e in op_productos.productos_para_elegir(conn, _para(para))]}

    @rutas.post("/productos", status_code=201)
    async def post_producto(request: Request):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            cultivo = referencia(d.get("cultivo_id"), "cultivo_id", "El cultivo no existe.")
            try:
                producto_id = op_productos.crear_producto(
                    conn,
                    nombre=texto_o_nada(d.get("nombre"), "nombre", "el nombre"),
                    categoria=d.get("categoria"), unidad=d.get("unidad"),
                    precio_usd=numero_texto(d.get("precio_usd"), "precio_usd", "el precio"),
                    cultivo_id=cultivo,
                    variedad=texto_o_nada(d.get("variedad"), "variedad", "la variedad"),
                    kg_por_bolsa=numero_texto(d.get("kg_por_bolsa"), "kg_por_bolsa", "el peso por bolsa"),
                    semillas_por_bolsa=numero_texto(d.get("semillas_por_bolsa"), "semillas_por_bolsa",
                                                    "las semillas por bolsa"),
                    concentracion_pct=numero_texto(d.get("concentracion_pct"), "concentracion_pct",
                                                   "la concentración"),
                    tipo_repuesto=d.get("tipo_repuesto"),
                    modelo=texto_o_nada(d.get("modelo"), "modelo", "el modelo"),
                    rodado=texto_o_nada(d.get("rodado"), "rodado", "el rodado"))
            except NoExiste as e:
                raise ErrorValidacion(str(e), "cultivo_id") from None
            return _encontrado(op_productos.obtener_producto(conn, producto_id))
        return await con_cuerpo(request, operacion, estado=201)

    @rutas.post("/productos/{producto_id}/precio", status_code=204)
    async def post_precio(request: Request, producto_id: str):
        def operacion(conn, cuerpo):
            precio = numero_texto(objeto(cuerpo).get("precio_usd"), "precio_usd", "el precio")
            op_productos.cambiar_precio(conn, uuid_de(producto_id), precio)   # RN-30, decisión del 13/12/2026
        return await con_cuerpo(request, operacion, estado=204)

    # Labores (RF-08 a RF-10, RF-27) --------------------------------------------------------------------------------

    @rutas.post("/labores/revisar")
    async def revisar(request: Request):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            r = como_dato_invalido(lambda: op_labores.revisar_labor(conn, _datos_labor(d, hoy())))
            return revision_json(r, d)
        return await con_cuerpo(request, operacion)

    @rutas.post("/labores", status_code=201)
    async def guardar(request: Request):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            r = como_dato_invalido(lambda: op_labores.guardar_labor(conn, _datos_labor(d, hoy())))
            return {**_labor(r.labor), "avisos": r.avisos}   # pueden no ser los de revisar: otra carga en el medio
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    # La misma labor en varios lotes: una carga por lote, todas en la misma transacción.

    @rutas.post("/labores/varias/revisar")
    async def revisar_varias(request: Request):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            r = como_dato_invalido(lambda: op_labores.revisar_varias(conn, _datos_varias(d, hoy())))
            return {"labores": [revision_json(op_labores.Revision(l, []), d) for l in r.labores], "avisos": r.avisos}
        return await con_cuerpo(request, operacion)

    @rutas.post("/labores/varias", status_code=201)
    async def guardar_varias(request: Request):
        def operacion(conn, cuerpo):
            d = objeto(cuerpo)
            r = como_dato_invalido(lambda: op_labores.guardar_varias(conn, _datos_varias(d, hoy())))
            return {"labores": [_labor(l) for l in r.labores], "avisos": r.avisos}
        return await con_cuerpo(request, operacion, estado=201, es_carga=True)

    @rutas.get("/labores")
    def get_labores(request: Request, desde: str | None = None, hasta: str | None = None,
                    lote_id: str | None = None):
        with sesion(request) as (conn, _s):
            h = fecha(hasta, "hasta") if hasta else hoy()
            de = fecha(desde, "desde") if desde else max(h, date(1, 1, 31)) - timedelta(days=DIAS_POR_DEFECTO)
            if de > h:
                raise ErrorValidacion("La fecha desde no puede ser posterior a la fecha hasta.", "desde")
            lote = referencia(lote_id, "lote_id", "El lote no existe.") if lote_id else None
            return {"desde": de.isoformat(), "hasta": h.isoformat(),
                    "labores": [_labor(l) for l in op_labores.listar_labores(conn, de, h, lote)]}

    @rutas.post("/labores/{labor_id}/anular", status_code=204)
    async def anular(request: Request, labor_id: str):
        def operacion(conn, cuerpo):
            motivo = objeto(cuerpo, opcional=True).get("motivo")
            if motivo is not None and not isinstance(motivo, str):
                raise ErrorValidacion("El motivo tiene que ser un texto.", "motivo")
            op_labores.anular_labor(conn, uuid_de(labor_id), motivo)
        return await con_cuerpo(request, operacion, estado=204, es_carga=True)

    # Editar: el mismo cuerpo que al cargar, con todos los datos. Por dentro se anula y se carga corregida.

    @rutas.post("/labores/{labor_id}/editar/revisar")
    async def revisar_edicion(request: Request, labor_id: str):
        def operacion(conn, cuerpo):
            e = _editar(op_labores.revisar_edicion, conn, labor_id, objeto(cuerpo), hoy())
            return {**revision_json(op_labores.Revision(e.labor, e.avisos), cuerpo), "cambios": cambios_json(e.cambios)}
        return await con_cuerpo(request, operacion)

    @rutas.post("/labores/{labor_id}/editar")
    async def editar(request: Request, labor_id: str):
        def operacion(conn, cuerpo):
            e = _editar(op_labores.editar_labor, conn, labor_id, objeto(cuerpo), hoy())
            return {**_labor(e.labor), "avisos": e.avisos}
        return await con_cuerpo(request, operacion, es_carga=True)


def _editar(operacion: Callable, conn, labor_id: str, d: dict, hoy: date) -> op_labores.Edicion:
    """`mantener_costo`: no se tocó el costo del servicio. Para quien no ve costos vale aunque no lo mande, si no dice otro."""
    id_ = uuid_de(labor_id)
    op_labores.obtener_labor(conn, id_)                  # si no existe o ya se anuló, 404 y no un dato inválido
    mantener = booleano(d.get("mantener_costo"), "mantener_costo")
    if mantener and d.get("costo_real") is not None:
        raise ErrorValidacion("El costo se mantiene o se cambia, no las dos.", "costo_real.importe")
    mantener = mantener or (d.get("costo_real") is None and not ve_costos(conn))      # no lo ve: no lo puede sacar sin saber
    return como_dato_invalido(lambda: operacion(conn, id_, _datos_labor(d, hoy), mantener))


def cambios_json(cambios: list[op_labores.Cambio]) -> list[dict]:
    return [{"dato": c.dato, "antes": c.antes, "despues": c.despues} for c in cambios]


# Cuerpo de una labor ----------------------------------------------------------------------------------------------

def como_dato_invalido(f: Callable[[], Any]) -> Any:
    """En revisar y guardar, lo que "no existe" es un dato del cuerpo (lote, cultivo, producto): 422, no 404."""
    try:
        return f()
    except NoExiste as e:
        raise ErrorValidacion(str(e), e.campo) from None


_SIN_TEMPORALES = ("Los temporales ya no se cargan: la carpida manual va con el costo o con su precio por ha de "
                   "referencia.")
_SIN_PERSONAL_PROPIO = ("El personal propio ya no se carga: la carpida manual va con el costo o con su precio por ha "
                        "de referencia.")


def _sin_tipo_de_cambio(d: dict, campo: str) -> None:
    """El tipo de cambio no se dice en una labor: la base usa el actual (RN-16; decisión del 4/12/2026)."""
    tc = d.get("tipo_cambio")
    if tc is not None and not (isinstance(tc, str) and not tc.strip()):
        raise ErrorValidacion("El tipo de cambio no se carga: se usa el actual.", campo)


def costo_dicho(d: dict) -> tuple[str, str | None, str | None]:
    """El `costo_real` del cuerpo: moneda, importe por ha e importe total (uno de los dos, o ninguno si no se dijo)."""
    real = d.get("costo_real")
    if real is None:
        return "USD", None, None
    real = objeto(real)
    if real.get("por") not in ("ha", "total"):
        raise ErrorValidacion("Elegí si el importe es por ha o total.", "costo_real.por")
    importe = numero_texto(real.get("importe"), "costo_real.importe", "el importe")
    if importe is None:
        raise ErrorValidacion("Falta el importe.", "costo_real.importe")
    moneda = real.get("moneda")
    if moneda not in ("USD", "ARS"):
        raise ErrorValidacion("Elegí la moneda del importe.", "costo_real.moneda")
    _sin_tipo_de_cambio(real, "costo_real.tipo_cambio")
    return (moneda, importe, None) if real["por"] == "ha" else (moneda, None, importe)


def _datos_labor(d: dict, hoy: date) -> op_labores.DatosLabor:
    lote = referencia(d.get("lote_id"), "lote_id", "El lote no existe.")
    if d.get("fecha") is None:
        raise ErrorValidacion("Falta la fecha.", "fecha")
    tipo = d.get("tipo")
    if tipo is not None and not isinstance(tipo, str):
        raise ErrorValidacion("Ese tipo de labor no existe.", "tipo")
    ha = d.get("ha")
    if ha is None or (isinstance(ha, str) and not ha.strip()):
        raise ErrorValidacion("Faltan las ha.", "ha")
    moneda, precio_ha, costo = costo_dicho(d)
    # Decisión del 17/12/2026: la carpida se costea por ha; ya no se cargan temporales ni personal propio.
    if d.get("temporales") is not None:
        raise ErrorValidacion(_SIN_TEMPORALES, "temporales")
    if booleano(d.get("personal_propio"), "personal_propio"):
        raise ErrorValidacion(_SIN_PERSONAL_PROPIO, "personal_propio")
    lista = d.get("insumos") or []
    if not isinstance(lista, list):
        raise ErrorValidacion("Los insumos tienen que ir en una lista.", "insumos")
    insumos = []
    for n, i in enumerate(lista):
        i = objeto(i)
        insumos.append(op_labores.preparar_insumo(
            n, referencia(i.get("producto_id"), f"insumos.{n}.producto_id", "El producto no existe."),
            referencia(i.get("catalogo_id"), f"insumos.{n}.catalogo_id", "El producto no está en el catálogo."),
            i.get("unidad"),
            numero_texto(i.get("dosis_ha"), f"insumos.{n}.dosis_ha", "la dosis por ha"),
            numero_texto(i.get("cantidad"), f"insumos.{n}.cantidad", "la cantidad")))
    return op_labores.preparar_labor(
        hoy=hoy, lote_id=lote, tipo_labor=tipo, fecha=fecha(d["fecha"], "fecha"),
        ha=numero_texto(ha, "ha", "las ha"),
        contratado=booleano(d.get("contratado"), "contratado"),
        cultivo_id=referencia(d.get("cultivo_id"), "cultivo_id", "El cultivo no existe."),
        descripcion=texto_o_nada(d.get("descripcion"), "descripcion", "la descripción"),
        moneda=moneda, precio_ha_declarado=precio_ha, costo_declarado=costo,
        insumos=insumos,
        distancia_surcos_cm=numero_texto(d.get("distancia_surcos_cm"), "distancia_surcos_cm",
                                         "la distancia entre surcos"),
        resiembra=booleano(d.get("resiembra"), "resiembra"),
        notas=texto_o_nada(d.get("notas"), "notas", "las notas"))


def _datos_varias(d: dict, hoy: date) -> list[op_labores.DatosLabor]:
    """El cuerpo de una labor con `lotes` (cada uno con sus ha) en lugar de `lote_id` y `ha`."""
    lotes = d.get("lotes")
    if lotes is not None and not isinstance(lotes, list):
        raise ErrorValidacion("Los lotes tienen que ir en una lista.", "lotes")
    if lotes is not None and len(lotes) > op_labores.MAXIMO_LOTES:
        raise ErrorValidacion(f"Se pueden cargar hasta {op_labores.MAXIMO_LOTES} lotes a la vez.", "lotes")
    datos = []
    for n, lote in enumerate(lotes or []):
        lote = objeto(lote)
        try:
            datos.append(_datos_labor({**d, "lote_id": lote.get("lote_id"), "ha": lote.get("ha")}, hoy))
        except ErrorValidacion as e:
            if e.campo in ("lote_id", "ha"):
                e.campo = f"lotes.{n}.{e.campo}"
            raise
    return op_labores.preparar_varias(datos)


# Respuestas -------------------------------------------------------------------------------------------------------

def _campo(c: op_campos.Campo) -> dict:
    return {"id": str(c.id), "nombre": c.nombre, "archivado": c.archivado, "lotes": [_lote(l) for l in c.lotes],
            "zonas_lluvia": _zonas(c.zonas),
            "ubicacion": {"latitud": numero_json(c.ubicacion.latitud), "longitud": numero_json(c.ubicacion.longitud)}
            if c.ubicacion else None}


def _ubicacion(valor) -> op_campos.Ubicacion | None:
    """La del cuerpo: null la saca."""
    if valor is None:
        return None
    if not isinstance(valor, dict):
        raise ErrorValidacion("El pedido no es válido.", "ubicacion")
    return op_campos.preparar_ubicacion(*(numero_texto(valor.get(que), "ubicacion", f"la {que}") for que in ("latitud", "longitud")))


def _zonas(zonas) -> list[dict]:
    return [{"id": str(z.id), "nombre": z.nombre} for z in zonas]


def _lote(l: op_campos.Lote) -> dict:
    ciclo = None
    if l.ciclo is not None:
        c = l.ciclo
        ciclo = {"id": str(c.id), "estado": c.estado, "nombre": c.nombre,
                 "cultivo": {"id": str(c.cultivo_id), "nombre": c.cultivo} if c.cultivo_id else None,
                 "fecha_inicio": c.fecha_inicio.isoformat(), "ha_limpias": str(c.ha_limpias)}
    return {"id": str(l.id), "campo_id": str(l.campo_id), "nombre": l.nombre, "ha_limpias": str(l.ha_limpias),
            "ha_monte": str(l.ha_monte), "ha_totales": str(l.ha_totales), "ciclo": ciclo,
            "zonas_lluvia": {"propias": l.zonas_propias, "zonas": _zonas(l.zonas)}}


def _vigente(v: op_valores.Vigente) -> dict:
    return {"valor": _texto(v.valor), "vigente_desde": v.vigente_desde.isoformat() if v.vigente_desde else None}


def _equipos(cargados: dict[str, op_ordenes.TanqueCaldo]) -> list[dict]:
    """El tanque y el caldo de cada equipo, para las órdenes del plaguero; null si el dueño todavía no los cargó."""
    return [{"equipo": e, "nombre": nombre, "tanque": numero_json(cargados[e].tanque_l) if e in cargados else None,
             "caldo": numero_json(cargados[e].caldo_l_ha) if e in cargados else None}
            for e, nombre in op_ordenes.NOMBRE_EQUIPO.items()]


def _para(valor: str | None) -> str:
    """?para=compra trae todo lo que se compra; sin eso, solo los insumos de una labor (RN-36)."""
    return "compra" if valor == "compra" else "labor"


def _encontrado(e: op_productos.Encontrado) -> dict:
    r = {"producto_id": _texto(e.producto_id), "catalogo_id": _texto(e.catalogo_id), "origen": e.origen,
         "nombre": e.nombre, "categoria": e.categoria, "unidad": e.unidad,
         "cultivo": {"id": str(e.cultivo_id), "nombre": e.cultivo} if e.cultivo_id else None,
         "kg_por_bolsa": _texto(e.kg_por_bolsa), "semillas_por_bolsa": e.semillas_por_bolsa}
    if e.categoria == "repuesto":
        r["modelo"], r["rodado"] = e.modelo, e.rodado
    if e.ve_costos:                              # RB-18, RB-26: sin costos, ni el precio ni si está pendiente
        r["precio_usd"] = _texto(e.precio_usd)
        r["precio_pendiente"] = e.precio_pendiente
    return r


def _tipo(l: op_labores.Labor) -> dict:
    return {"codigo": l.tipo_labor, "nombre": l.tipo_labor_nombre, "equipo": l.equipo}


def _con_costos(destino: dict, **importes) -> dict:
    """Agrega los importes solo si el rol los ve (las operaciones los dejan en None si no)."""
    destino.update({k: _texto(v) for k, v in importes.items() if v is not None})
    return destino


def _costos(l: op_labores.Labor) -> dict | None:
    c = l.costos
    if c is None:
        return None
    r = {"precio_servicio_ha_usd": _texto(c.precio_servicio_ha_usd),
         "costo_servicio_usd": _texto(c.costo_servicio_usd), "costo_insumos_usd": _texto(c.costo_insumos_usd),
         "costo_total_usd": _texto(c.costo_total_usd), "costo_total_ha_usd": _texto(c.costo_total_ha_usd),
         "costo_incompleto": c.costo_incompleto}
    return r if c.iva is None else {**r, "iva": iva_json(c.iva)}


def _temporales(l: op_labores.Labor) -> dict | None:
    """Solo en labores de antes del 17/12/2026, para leer."""
    t = l.temporales
    if t is None:
        return None
    r = {"personas": t.personas, "dias": str(t.dias)}
    if l.costos is not None:
        r["pago_dia"] = _texto(t.pago_dia)
        r["moneda"] = t.moneda
        r["tipo_cambio"] = _texto(t.tipo_cambio)
        r["costo_usd"] = _texto(t.costo_usd)
    return r


def _labor(l: op_labores.Labor) -> dict:
    r = {
        "id": str(l.id),
        "fecha": l.fecha.isoformat(),
        "lote": {"id": str(l.lote_id), "nombre": l.lote, "campo": l.campo},
        "ciclo": {"id": str(l.ciclo_id), "nombre": l.ciclo, "estado": l.ciclo_estado},
        "tipo": _tipo(l),
        "ha": str(l.ha),
        "distancia_surcos_cm": _texto(l.distancia_surcos_cm),
        "resiembra": l.resiembra,
        "notas": l.notas,
        "cultivo": {"id": str(l.cultivo_id), "nombre": l.cultivo} if l.cultivo_id else None,
        "descripcion": l.descripcion,
        "contratado": l.contratado,
        "personal_propio": l.personal_propio,
        "temporales": _temporales(l),
        "insumos": [_con_costos({"producto": {"id": str(i.producto_id), "nombre": i.producto,
                                              "unidad": i.unidad_producto},
                                 "dosis_ha": str(i.dosis_ha), "unidad_dosis": i.unidad,
                                 "cantidad_producto": str(i.cantidad_producto)},
                                precio_unitario_usd=i.precio_unitario_usd, costo_usd=i.costo_usd)
                    for i in l.insumos],
        "origen": l.origen,
        "creado_por": {"id": str(l.creado_por), "nombre": l.creado_por_nombre},
        "creado_en": l.creado_en.astimezone(ZONA).isoformat(timespec="seconds"),
        "puede_anular": l.puede_anular,
    }
    if l.costos is not None:
        r["costos"] = _costos(l)
        r["costo_real"] = _costo_real(l)
    return r


def _costo_real(l: op_labores.Labor) -> dict | None:
    c = l.costo_real
    if c is None:
        return None
    return {"importe": str(c.importe), "por": c.por, "moneda": c.moneda, "tipo_cambio": _texto(c.tipo_cambio)}


def revision_json(r: op_labores.Revision, pedido: dict) -> dict:
    """Lo que se va a guardar. Un producto que se copia del catálogo todavía no tiene id: va su catalogo_id."""
    l = r.labor
    pedidos = pedido.get("insumos") or []
    insumos = []
    for n, i in enumerate(l.insumos):
        del_catalogo = n < len(pedidos) and isinstance(pedidos[n], dict) and pedidos[n].get("producto_id") is None
        insumos.append(_con_costos(
            {"producto": {"id": None if del_catalogo else str(i.producto_id), "catalogo_id": _texto(i.catalogo_id),
                          "nombre": i.producto, "unidad": i.unidad_producto},
             "dosis_ha": str(i.dosis_ha), "unidad_dosis": i.unidad, "cantidad_producto": str(i.cantidad_producto),
             "stock_despues": str(i.stock_despues)},
            precio_unitario_usd=i.precio_unitario_usd, costo_usd=i.costo_usd))
    respuesta = {
        "lote": {"id": str(l.lote_id), "nombre": l.lote, "campo": l.campo},
        "fecha": l.fecha.isoformat(),
        "tipo": _tipo(l),
        "ha": str(l.ha),
        "distancia_surcos_cm": _texto(l.distancia_surcos_cm),
        "resiembra": l.resiembra,
        "notas": l.notas,
        "descripcion": l.descripcion,
        "personal_propio": l.personal_propio,
        "temporales": _temporales(l),
        "ciclo": {"nombre": l.ciclo, "ha_limpias": str(l.ciclo_ha_limpias), "nuevo": l.ciclo_nuevo},
        "cultivo": {"id": str(l.cultivo_id), "nombre": l.cultivo} if l.cultivo_id else None,
        "contratado": l.contratado,
        "insumos": insumos,
        "avisos": r.avisos,
    }
    if l.costos is not None:
        respuesta["costos"] = _costos(l)
        respuesta["costo_real"] = _costo_real(l)
    return respuesta


_ = Decimal                                      # los importes llegan como Decimal desde las operaciones
