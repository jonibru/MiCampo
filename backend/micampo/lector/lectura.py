"""Lee un documento: el QR, el modelo y los controles, en ese orden de confianza."""
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

from micampo.lector import controles, formato
from micampo.lector.archivo import Archivo
from micampo.lector.qr import DatosQR
from micampo.lector.qr import leer as leer_qr

# La llamada al modelo la pone cada proyecto: (instrucciones, contenido, esquema) -> (respuesta, lo que costó).
Llamar = Callable[[str, list[dict], dict], tuple[dict, object]]


@dataclass(frozen=True)
class Lectura:
    datos: dict                     # los de formato.py; un dato que no está es None
    qr: DatosQR | None
    avisos: tuple[str, ...]         # lo que no cierra y tiene que mirar una persona

    @property
    def comprobante(self) -> str | None:
        """«A 0003-00012345», siempre igual escrito: sirve para saber si ya se cargó."""
        d = self.datos
        if d["numero"] is None or d["punto_venta"] is None or d["punto_venta"] > 99_999 or d["numero"] > 99_999_999:
            return None
        numero = f"{d['punto_venta']:04d}-{d['numero']:08d}"
        return f"{d['letra']} {numero}" if d["letra"] else numero


def _numero(valor) -> Decimal | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        d = Decimal(str(valor))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _texto(valor) -> str | None:
    return " ".join(valor.split()) or None if isinstance(valor, str) else None


def _fecha(valor) -> date | None:
    try:
        return date.fromisoformat(valor)
    except (TypeError, ValueError):
        return None


def _ordenar(crudo: dict) -> dict:
    """La respuesta con todos los campos (None si vienen vacíos), los números exactos y la fecha como fecha."""
    d = {campo: crudo.get(campo) or None for campo in ("tipo_documento", "legible", "precios_de_los_renglones", *formato.CABECERA)}
    for campo in ("neto", "iva", "otros_impuestos", "total", "total_en_dolares", "tipo_cambio"):
        d[campo] = _numero(d[campo])
    for campo in ("punto_venta", "numero"):
        n = _numero(d[campo])
        d[campo] = int(n) if n is not None and n > 0 else None
    d["sin_entregar"] = crudo.get("sin_entregar") is True
    d["emisor"], d["fecha"] = _texto(d["emisor"]), _fecha(d["fecha"])
    d["cuit_emisor"] = re.sub(r"\D", "", d["cuit_emisor"] or "") or None
    d["cae"] = re.sub(r"\D", "", d["cae"] or "") or None
    d["renglones"] = []
    for r in crudo.get("renglones") or []:
        renglon = {campo: None if r.get(campo) == "" else r.get(campo) for campo in ("descripcion", "producto", *formato.RENGLON)}
        for campo in ("cantidad", "contenido", "precio_unitario", "descuento_pct", "importe"):
            renglon[campo] = _numero(renglon[campo])
        for campo in ("descripcion", "producto", "cultivo"):
            renglon[campo] = _texto(renglon[campo])
        renglon["producto"] = renglon["producto"] or renglon["descripcion"]
        if renglon["producto"]:
            d["renglones"].append(renglon)
    return d


def leer(archivo: Archivo, llamar: Llamar, categorias: dict[str, str] | None = None, nota: str | None = None,
         hoy: date | None = None) -> tuple[Lectura, object]:
    """`categorias`: las del proyecto, con qué entra en cada una. `nota`: lo que la persona escribió junto con el archivo.
    `hoy`: para avisar si la fecha es futura. Devuelve la lectura y lo que costó la llamada, tal como lo informa `llamar`."""
    categorias = categorias or {}
    qr = leer_qr(archivo.imagenes)
    pedido = "Pasá este documento al formato."
    if nota:
        pedido += f"\nLa persona que lo mandó escribió: «{nota}»"
    crudo, uso = llamar(formato.instrucciones(categorias), [archivo.bloque, {"type": "text", "text": pedido}],
                        formato.esquema(categorias))
    datos, avisos = _ordenar(crudo), []
    if qr is not None:
        datos, avisos = controles.aplicar_qr(datos, qr)
    if datos["tipo_documento"] == "factura":
        avisos = avisos + controles.revisar(datos, hoy)
    return Lectura(datos, qr, tuple(avisos)), uso
