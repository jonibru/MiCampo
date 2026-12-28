"""El QR de los comprobantes electrónicos de ARCA (ex AFIP).

Es un enlace, https://www.afip.gob.ar/fe/qr/?p=<JSON en base64>, con el CUIT del emisor, el tipo y número, la fecha, el
importe y el CAE. No trae los productos. Tampoco está firmado: sirve para leer sin errores, no para probar que la factura
es auténtica (para eso hay que consultar el CAE en ARCA).
"""
import base64
import binascii
import json
import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import parse_qs, urlsplit

import zxingcpp

log = logging.getLogger(__name__)

_SITIOS = ("afip.gob.ar", "arca.gob.ar")
_MONEDAS = {"PES": "ARS", "DOL": "USD"}
# Código de ARCA: qué es y su letra.
TIPOS = {
    **{c: ("factura", letra) for c, letra in ((1, "A"), (6, "B"), (11, "C"), (51, "M"), (81, "A"), (82, "B"), (111, "C"),
                                              (118, "M"), (201, "A"), (206, "B"), (211, "C"))},
    **{c: ("nota_debito", letra) for c, letra in ((2, "A"), (7, "B"), (12, "C"), (52, "M"), (202, "A"), (207, "B"),
                                                  (212, "C"))},
    **{c: ("nota_credito", letra) for c, letra in ((3, "A"), (8, "B"), (13, "C"), (53, "M"), (203, "A"), (208, "B"),
                                                   (213, "C"))},
}


@dataclass(frozen=True)
class DatosQR:
    cuit: str
    punto_venta: int
    numero: int
    fecha: date | None
    total: Decimal | None
    moneda: str | None              # ARS, USD o None si es otra
    tipo: str | None                # "factura", "nota_credito", "nota_debito" o None si es otro comprobante
    letra: str | None
    cae: str | None


def interpretar(texto: str) -> DatosQR | None:
    """Los datos del enlace de ARCA, o None si es otro QR (el de Mercado Pago, por ejemplo) o está mal armado."""
    try:
        url = urlsplit(texto.strip())
        sitio = (url.hostname or "").lower()
        if not any(sitio == s or sitio.endswith("." + s) for s in _SITIOS):
            return None
        # En la URL un «+» del base64 llega como espacio, y muchos sistemas le sacan los «=» del final.
        p = parse_qs(url.query)["p"][0].replace(" ", "+").replace("-", "+").replace("_", "/").rstrip("=")
        d = json.loads(base64.b64decode(p + "=" * (-len(p) % 4), validate=True), parse_float=Decimal)
        cuit, cae = str(d["cuit"]), d.get("codAut")
        if len(cuit) != 11 or not cuit.isdigit():
            return None
        try:
            fecha = date.fromisoformat(str(d.get("fecha")))
        except ValueError:
            fecha = None
        total = None if d.get("importe") is None else Decimal(str(d["importe"]))
        if total is not None and not total.is_finite():
            total = None
        tipo, letra = TIPOS.get(int(d["tipoCmp"]), (None, None))
        return DatosQR(cuit, int(d["ptoVta"]), int(d["nroCmp"]), fecha, total, _MONEDAS.get(d.get("moneda")), tipo, letra,
                       str(cae) if cae else None)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, InvalidOperation, binascii.Error):
        return None


def leer(imagenes) -> DatosQR | None:
    """El QR de ARCA de la foto o de las páginas. Que no haya o no se lea no es un error: quedan los datos del modelo."""
    for imagen in imagenes:
        try:
            codigos = zxingcpp.read_barcodes(imagen, formats=zxingcpp.BarcodeFormat.QRCode)
        except Exception as e:  # noqa: BLE001 - el QR es una ayuda: si falla, se sigue sin él
            log.warning("no se pudo buscar el QR: %s", type(e).__name__)
            continue
        for codigo in codigos:
            datos = interpretar(codigo.text)
            if datos is not None:
                return datos
    return None
