"""De la factura leída (micampo.lector) al borrador de una compra (RB-07, RF-04; pedido del 28/12/2026).

La factura entra por el mismo camino que «compré 200 litros de glifosato a 4,5»: acá solo se pasa a esa forma. Los productos
se buscan por nombre, lo que falta se pregunta y nada se carga sin el "Sí". Las cuentas las hace el sistema, no el modelo:
- Litros y kilos: 10 bidones de 20 l son 200 l. Si la factura no dice cuánto trae cada envase, se pregunta.
- El precio es el importe del renglón, que ya tiene el descuento. Uno en cero (bonificado) va sin precio, para que no baje el de
  referencia (RN-04).
- «LIFELINE (Glufosinato de amonio 28%)»: el producto lleva la concentración, para no tomarlo por uno de 20%, y si la marca no
  está entre los productos se busca el principio activo.
- Una factura en pesos que se paga en dólares va en dólares, al cambio que dice el papel: es lo que se debe (28/12/2026). El total en
  pesos y ese cambio quedan guardados con la compra (RN-01).
"""
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from micampo.bot.cargas.comun import a_texto, en_moneda, fmt_numero
from micampo.bot.textos import DOCUMENTO_COMBUSTIBLE, DOCUMENTO_SIN_PRODUCTOS, normalizar
from micampo.fechas import formatear_fecha
from micampo.lector import controles
from micampo.lector.lectura import Lectura

COMBUSTIBLE, SERVICIO = "combustible", "servicio"
# Con qué entra cada una, para el modelo. Las de una compra (productos.CATEGORIAS_COMPRA), más lo que no va por acá.
CATEGORIAS = {
    "herbicida": "mata malezas (glifosato, 2,4-D, atrazina, cletodim)",
    "insecticida": "mata insectos (cipermetrina, clorantraniliprole)",
    "fungicida": "contra hongos, también los curasemillas",
    "coadyuvante": "aceites agrícolas, tensioactivos, correctores de agua",
    "fertilizante": "urea, MAP, DAP, foliares, inoculantes",
    "semilla": "semillas para sembrar",
    "silobolsa": "bolsas para guardar grano",
    "repuesto": "filtros, correas, cubiertas y piezas de máquinas",
    COMBUSTIBLE: "gasoil, nafta",
    SERVICIO: "flete, mano de obra, pulverización, intereses, todo lo que no es un producto",
    "otro": "otro producto para el campo (alambre, lubricantes, herramientas)",
}
SIN_ENTREGAR = "Ojo: la factura dice que falta entregar mercadería. La sumo igual al stock."
_EN_LITROS_O_KILOS = ("herbicida", "insecticida", "fungicida", "coadyuvante", "fertilizante")
_ACTIVO = re.compile(r"\(\s*([^\W\d][^()+]{4,}?)\s*(\d+(?:[.,]\d+)?)\s*%\s*\)")      # uno solo: una mezcla se conoce por la marca
# «HYBRID SF AGUARA6 G2 180K PS»: híbrido, girasol en inglés y las semillas por bolsa no son la variedad.
_NO_ES_VARIEDAD = re.compile(r"\b(?:hybrid|h[ií]brido|h[ií]b\b\.?|sf|sunflower|\d+k(?:\s+ps)?)(?!\w)", re.IGNORECASE)
_POR_UNIDAD = ("silobolsa", "repuesto")
_BULTOS = ("bolsa", "envase", "unidad", "otra")


@dataclass
class DeFactura:
    extraido: dict                                          # como lo da el extractor de compras
    factura: dict                                           # lo que queda en el borrador además de la compra
    avisos: list[str] = field(default_factory=list)         # van una sola vez, antes de la primera pregunta
    sin_compra: list[str] = field(default_factory=list)     # la respuesta si no hay ningún producto para cargar


def _cantidad(r: dict) -> tuple[Decimal | None, str | None, Decimal | None]:
    """La cantidad, su unidad y los kilos por bolsa (semillas). Sin cantidad si no se sabe cuánto trae cada envase."""
    cantidad, unidad, contenido, en = r["cantidad"], r["unidad"], r["contenido"], r["contenido_unidad"]
    if r["categoria"] == "semilla" and unidad in _BULTOS:
        return cantidad, "bolsa", contenido if en == "kg" else None
    if r["categoria"] in _POR_UNIDAD:
        return cantidad, "unidad" if unidad in _BULTOS else unidad, None
    if unidad not in _BULTOS and unidad is not None:
        return cantidad, unidad, None
    if contenido and en and cantidad is not None:
        return cantidad * contenido, en, None
    if r["categoria"] in _EN_LITROS_O_KILOS or unidad in ("envase", "otra"):
        return None, None, None
    return cantidad, unidad, None


def _combustible(r: dict) -> str:
    """El combustible leído, con sus litros si se saben: «10.000 l de Diesel 500»."""
    cantidad, unidad, _ = _cantidad(r)
    return f"{fmt_numero(cantidad)} l de {r['producto']}" if cantidad is not None and unidad == "l" else r["producto"]


def _nombre(r: dict, cultivos: set[str]) -> tuple[str, str | None]:
    """El producto y, si el papel lo aclara entre paréntesis, su principio activo con la concentración."""
    if r["categoria"] == "semilla":
        # Sin el cultivo, que va aparte: «Girasol ADV5505» se parece a cualquier otro girasol. Uno que no está en la lista
        # no va aparte en ningún lado («Vicia Villosa»): se queda en el nombre.
        cultivo = normalizar(r["cultivo"] or "")
        cultivo = cultivo if cultivo in cultivos else ""
        palabras = [p for p in _NO_ES_VARIEDAD.sub(" ", r["producto"]).split() if normalizar(p) != cultivo]
        return " ".join(palabras) or r["producto"], None
    m = _ACTIVO.search(r["descripcion"] or "") if r["categoria"] in _EN_LITROS_O_KILOS else None
    if m is None:
        return r["producto"], None
    numero = m[2].replace(".", ",")
    # El modelo a veces deja el principio activo pegado a la marca, con o sin paréntesis.
    con_activo = re.compile(rf"\(?\s*{re.escape(m[1])}\s*(?:{re.escape(m[2])}\s*%)?\s*\)?", re.IGNORECASE)
    nombre = " ".join(con_activo.sub(" ", r["producto"]).split()) or m[1]
    if numero not in re.findall(r"\d+(?:,\d+)?", nombre.replace(".", ",")):
        nombre += f" {numero}%"
    return nombre, f"{m[1]} {numero}%"


def pasar(lectura: Lectura, cultivos: Iterable[str] = ()) -> DeFactura:
    """`cultivos`: los nombres de la lista de cultivos."""
    d, items, avisos, afuera, gasoil = lectura.datos, [], [], [], []
    cultivos = {normalizar(c) for c in cultivos}
    cambio = controles.cambio_a_dolares(d)
    for r in d["renglones"]:
        if r["categoria"] in (SERVICIO, COMBUSTIBLE):
            if r["categoria"] == SERVICIO:
                afuera.append(r["producto"])
            else:
                gasoil.append(_combustible(r))
            continue
        cantidad, unidad, kg_por_bolsa = _cantidad(r)
        importe = controles.importe_del_renglon(r)
        del_papel = None
        if importe and cambio:
            del_papel = {"importe": a_texto(importe), "moneda": d["moneda"]}
            importe = en_moneda(importe, "USD", cambio)
        if cantidad is None and r["cantidad"] is not None:
            avisos.append(f"{r['producto']}: la factura dice {fmt_numero(r['cantidad'])} y no aclara cuánto trae cada envase.")
        producto, activo = _nombre(r, cultivos)
        items.append({"producto": producto, "principio_activo": activo, "de_factura": True, "cantidad": cantidad, "unidad": unidad, "precio": importe or None,
                      "precio_por": "total" if importe else None, "precio_original": del_papel, "categoria": r["categoria"],
                      "cultivo": r["cultivo"], "kg_por_bolsa": kg_por_bolsa})
    no_es_producto = f"No cargo lo que no es un producto: {', '.join(afuera)}." if afuera else None
    if no_es_producto:
        avisos.append(no_es_producto)
    if gasoil:
        avisos.append(f"El combustible no lo cargo desde la factura ({', '.join(gasoil)}): mandámelo por audio o por texto.")
    if d["fecha"] is None:
        avisos.append("No pude leer la fecha de la factura: puse la de hoy.")
    con_iva = controles.precios_con_iva(d)
    extraido = {"items": items, "items_quitar": [], "moneda": "USD" if cambio else d["moneda"], "proveedor": d["emisor"],
                "fecha_dicha": f"{d['fecha']:%d/%m/%Y}" if d["fecha"] else None,
                "iva": None if con_iva is None else "incluido" if con_iva else "aparte"}
    cuit = d["cuit_emisor"] if controles.cuit_valido(d["cuit_emisor"]) else None
    factura = {"comprobante": lectura.comprobante, "cuit": cuit, "total": a_texto(d["total"]), "moneda": d["moneda"],
               "avisos": list(lectura.avisos)}
    if d["sin_entregar"]:                                   # se suma igual (dueño, 28/12/2026)
        factura["avisos"].append(SIN_ENTREGAR)
    if cambio:
        factura |= {"tipo_cambio": a_texto(cambio), "total_en_dolares": a_texto(d["total_en_dolares"])}
    if gasoil:      # un mensaje solo: «mandámelo por audio» y «no encontré productos» juntos se contradicen
        sin_compra = [" ".join(filter(None, (DOCUMENTO_COMBUSTIBLE.format(que=" y ".join(gasoil)), no_es_producto)))]
    else:
        sin_compra = [*avisos, DOCUMENTO_SIN_PRODUCTOS]
    return DeFactura(extraido, factura, avisos, sin_compra)


def resumen(lectura: Lectura) -> str:
    """Lo leído en un renglón: queda como la transcripción del mensaje, para el historial y para seguir la charla."""
    d = lectura.datos
    partes = [f"[{d['tipo_documento'].replace('_', ' ')}]", lectura.comprobante, d["emisor"],
              formatear_fecha(d["fecha"]) if d["fecha"] else None,
              ", ".join(r["descripcion"] or r["producto"] for r in d["renglones"]) or None,
              f"total {controles.plata(d['total'], d['moneda'])}" if d["total"] is not None else None]
    return " · ".join(p for p in partes if p)
