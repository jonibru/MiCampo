"""El archivo que llegó: se controla antes de gastar en el modelo y se deja en un formato que el modelo acepta."""
import base64
import io
import threading
from dataclasses import dataclass

import pypdfium2 as pdfium
from PIL import Image, ImageOps, UnidentifiedImageError

IMAGENES = ("image/jpeg", "image/png", "image/webp")
PDF = "application/pdf"
TIPOS = (*IMAGENES, PDF)
TAMANO_MAXIMO = 20 * 1024 * 1024        # en base64 crece un tercio y la API acepta pedidos de hasta 32 MB
PAGINAS_MAXIMAS = 10
PIXELES_MAXIMOS = 50_000_000            # una foto de celular tiene entre 12 y 50 millones
LADO_MAXIMO = 2576                      # más grande, el modelo la achica igual
_LADO_PARA_QR = 2500

# pdfium no se puede usar desde dos hilos a la vez.
_PDFIUM = threading.Lock()


class ErrorArchivo(Exception):
    """El archivo no se puede leer. `motivo`: "tipo", "tamano", "paginas", "clave" o "roto"."""

    def __init__(self, motivo: str):
        super().__init__(motivo)
        self.motivo = motivo


@dataclass(frozen=True)
class Archivo:
    bloque: dict                        # como lo recibe la API de Claude
    imagenes: tuple[Image.Image, ...]   # la foto, o la primera y la última página: donde va el QR


def tipo_base(tipo_mime: str | None) -> str:
    return (tipo_mime or "").split(";", 1)[0].strip().lower()


def se_puede_leer(tipo_mime: str | None) -> bool:
    return tipo_base(tipo_mime) in TIPOS


def _bloque(clase: str, tipo: str, datos: bytes) -> dict:
    return {"type": clase, "source": {"type": "base64", "media_type": tipo,
                                      "data": base64.standard_b64encode(datos).decode("ascii")}}


def _abrir_imagen(datos: bytes) -> Archivo:
    try:
        with Image.open(io.BytesIO(datos), formats=("JPEG", "PNG", "WEBP")) as original:
            if original.width * original.height > PIXELES_MAXIMOS:
                raise ErrorArchivo("tamano")
            original.draft("RGB", (_LADO_PARA_QR, _LADO_PARA_QR))   # un JPEG enorme se abre ya achicado: menos memoria
            imagen = ImageOps.exif_transpose(original)           # la foto sacada de costado, derecha
            if imagen.mode in ("RGBA", "LA", "PA", "P"):         # lo transparente es papel blanco, no negro
                imagen = imagen.convert("RGBA")
                fondo = Image.new("RGBA", imagen.size, "white")
                imagen = Image.alpha_composite(fondo, imagen)
            imagen = imagen.convert("RGB")
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError) as e:
        raise ErrorArchivo("roto") from e
    chica = imagen.copy()
    chica.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
    salida = io.BytesIO()
    chica.save(salida, "JPEG", quality=90)
    return Archivo(_bloque("image", "image/jpeg", salida.getvalue()), (imagen,))


def _abrir_pdf(datos: bytes) -> Archivo:
    with _PDFIUM:
        try:
            pdf = pdfium.PdfDocument(datos)
        except pdfium.PdfiumError as e:
            raise ErrorArchivo("clave" if "password" in str(e).lower() else "roto") from e
        try:
            paginas = len(pdf)
            if not paginas:
                raise ErrorArchivo("roto")
            if paginas > PAGINAS_MAXIMAS:
                raise ErrorArchivo("paginas")
            imagenes = []
            for n in dict.fromkeys((0, paginas - 1)):
                pagina = pdf[n]
                escala = _LADO_PARA_QR / max(*pagina.get_size(), 1)
                imagenes.append(pagina.render(scale=escala).to_pil().convert("RGB"))
        except pdfium.PdfiumError as e:
            raise ErrorArchivo("roto") from e
        finally:
            pdf.close()
    return Archivo(_bloque("document", PDF, datos), tuple(imagenes))


def abrir(datos: bytes, tipo_mime: str) -> Archivo:
    if not se_puede_leer(tipo_mime):
        raise ErrorArchivo("tipo")
    if len(datos) > TAMANO_MAXIMO:
        raise ErrorArchivo("tamano")
    return _abrir_pdf(datos) if tipo_base(tipo_mime) == PDF else _abrir_imagen(datos)
