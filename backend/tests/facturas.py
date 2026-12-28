"""Facturas inventadas para los tests del lector: la foto o el PDF, con su QR, y lo que devolvería el modelo al leerlas."""
import base64
import io
import json
from decimal import Decimal

import zxingcpp
from fpdf import FPDF
from PIL import Image, ImageDraw

CUIT = "30500010912"            # el del Banco Nación: público y con el dígito que corresponde
OTRO_CUIT = "33693450239"


def enlace_qr(**cambios) -> str:
    datos = {"ver": 1, "fecha": "2026-12-01", "cuit": int(CUIT), "ptoVta": 3, "tipoCmp": 1, "nroCmp": 12345,
             "importe": 1210000, "moneda": "PES", "ctz": 1, "tipoDocRec": 80, "nroDocRec": 20111111112, "tipoCodAut": "E",
             "codAut": 76123456789012, **cambios}
    return "https://www.afip.gob.ar/fe/qr/?p=" + base64.b64encode(json.dumps(datos).encode()).decode()


def imagen_qr(enlace: str) -> Image.Image:
    codigo = zxingcpp.create_barcode(enlace, zxingcpp.BarcodeFormat.QRCode)
    vista = memoryview(codigo.to_image(scale=4))
    alto, ancho = vista.shape[:2]
    return Image.frombytes("L", (ancho, alto), vista.tobytes())


def foto(enlace: str | None = None, tipo: str = "JPEG", tamano=(1200, 1700)) -> bytes:
    hoja = Image.new("RGB", tamano, "white")
    ImageDraw.Draw(hoja).text((60, 60), "FACTURA A 0003-00012345", fill="black")
    if enlace:
        hoja.paste(imagen_qr(enlace).convert("RGB"), (60, 900))
    salida = io.BytesIO()
    hoja.save(salida, tipo)
    return salida.getvalue()


def pdf(enlace: str | None = None, paginas: int = 1, clave: str | None = None) -> bytes:
    hoja = FPDF()
    for _ in range(paginas):
        hoja.add_page()
        hoja.set_font("Helvetica", size=12)
        hoja.cell(text="FACTURA A 0003-00012345")
    if enlace:
        hoja.image(imagen_qr(enlace), x=10, y=200, w=50)
    if clave:
        hoja.set_encryption(owner_password=clave, user_password=clave)
    return bytes(hoja.output())


def renglon(producto: str = "Glifosato 48%", **cambios) -> dict:
    """10 bidones de 20 l a $ 100.000 cada uno. Un cambio en None saca el dato, como hace el modelo con lo que no está."""
    datos = {"descripcion": producto.upper() + " X 20 LTS", "producto": producto, "cantidad": 10, "unidad": "envase",
             "contenido": 20, "contenido_unidad": "l", "precio_unitario": 100000, "importe": 1000000,
             "categoria": "herbicida", **cambios}
    return {k: v for k, v in datos.items() if v is not None}


def leida(*renglones: dict, **cambios) -> dict:
    """Lo que devuelve el modelo: una factura A de $ 1.000.000 más IVA."""
    datos = {"tipo_documento": "factura", "legible": True, "letra": "A", "punto_venta": 3, "numero": 12345,
             "fecha": "2026-12-01", "emisor": "Agro Prueba SA", "cuit_emisor": CUIT, "moneda": "ARS",
             "precios_de_los_renglones": "sin_iva", "neto": Decimal("1000000"), "iva": Decimal("210000"),
             "total": Decimal("1210000"), "cae": "76123456789012", "renglones": list(renglones) or [renglon()], **cambios}
    return {k: v for k, v in datos.items() if v is not None}
