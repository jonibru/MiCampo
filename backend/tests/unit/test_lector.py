"""El lector de documentos, sin red ni base: archivo, QR de ARCA, controles y lo que se le pide al modelo."""
import ast
import base64
import io
import pathlib
from datetime import date
from decimal import Decimal

import facturas
import pytest
from micampo.bot.cargas.factura import CATEGORIAS, pasar, resumen
from micampo.bot.cargas.productos import CATEGORIAS_COMPRA
from micampo.lector import archivo, controles, formato, qr
from micampo.lector.lectura import leer
from PIL import Image

HOY = date(2026, 12, 3)


def lectura(respuesta, *, enlace=None, nota=None, pedidos=None):
    def llamar(sistema, contenido, esquema):
        if pedidos is not None:
            pedidos.append((sistema, contenido, esquema))
        return respuesta, "uso"
    resultado, uso = leer(archivo.abrir(facturas.foto(enlace), "image/jpeg"), llamar, CATEGORIAS, nota, HOY)
    assert uso == "uso"
    return resultado


# Independencia y esquema ------------------------------------------------------------------------------------------

def test_el_lector_no_depende_del_resto_del_proyecto():
    carpeta = pathlib.Path(archivo.__file__).parent
    for modulo in carpeta.glob("*.py"):
        for nodo in ast.walk(ast.parse(modulo.read_text(encoding="utf-8"))):
            nombres = [nodo.module or ""] if isinstance(nodo, ast.ImportFrom) else \
                [a.name for a in nodo.names] if isinstance(nodo, ast.Import) else []
            for nombre in nombres:
                assert not nombre.startswith("micampo") or nombre.startswith("micampo.lector"), f"{modulo.name}: {nombre}"


def test_el_esquema_entra_en_los_limites_de_la_api():
    """Sin datos opcionales ni de más de un tipo: con 23 opcionales, menos de los 24 permitidos, la API lo rechazó."""
    opcionales, uniones = 0, 0

    def recorrer(e):
        nonlocal opcionales, uniones
        uniones += "anyOf" in e or isinstance(e.get("type"), list)
        if e.get("type") == "object":
            assert e["additionalProperties"] is False
            opcionales += len(set(e["properties"]) - set(e["required"]))
            for sub in e["properties"].values():
                recorrer(sub)
        elif e.get("type") == "array":
            recorrer(e["items"])

    recorrer(formato.esquema(CATEGORIAS))
    assert opcionales == 0 and uniones == 0


def test_las_categorias_son_las_de_una_compra_mas_lo_que_no_va():
    assert set(CATEGORIAS) == {*CATEGORIAS_COMPRA, "combustible", "servicio"}
    assert "- herbicida: " in formato.instrucciones(CATEGORIAS)
    assert "categoria" not in formato.esquema({})["properties"]["renglones"]["items"]["properties"]


# Archivo ----------------------------------------------------------------------------------------------------------

def test_la_foto_grande_se_achica_y_se_endereza():
    foto = Image.new("RGB", (4000, 3000), "white")
    exif = foto.getexif()
    exif[0x0112] = 6                                       # sacada con el celular de costado
    salida = io.BytesIO()
    foto.save(salida, "JPEG", exif=exif)
    bloque = archivo.abrir(salida.getvalue(), "image/jpeg").bloque
    enviada = Image.open(io.BytesIO(base64.b64decode(bloque["source"]["data"])))
    assert enviada.size == (1932, 2576) and bloque["type"] == "image"


def test_un_png_transparente_queda_sobre_blanco():
    salida = io.BytesIO()
    Image.new("RGBA", (50, 50), (0, 0, 0, 0)).save(salida, "PNG")
    assert archivo.abrir(salida.getvalue(), "image/png").imagenes[0].getpixel((5, 5)) == (255, 255, 255)


def test_el_pdf_va_entero():
    datos = facturas.pdf(paginas=3)
    abierto = archivo.abrir(datos, "application/pdf; name=x")
    assert abierto.bloque["type"] == "document" and base64.b64decode(abierto.bloque["source"]["data"]) == datos
    assert len(abierto.imagenes) == 2                      # la primera y la última


@pytest.mark.parametrize("datos, tipo, motivo", [
    (b"x", "application/msword", "tipo"), (b"x", "image/jpeg", "roto"), (b"x", "application/pdf", "roto"),
    (facturas.pdf(clave="secreta"), "application/pdf", "clave"), (facturas.pdf(paginas=11), "application/pdf", "paginas"),
    (b"0" * (archivo.TAMANO_MAXIMO + 1), "application/pdf", "tamano"),
    (facturas.foto(tamano=(10_000, 6_100)), "image/jpeg", "tamano")],
    ids=["word", "foto rota", "pdf roto", "con clave", "largo", "pesado", "muchos pixeles"])
def test_lo_que_no_se_puede_leer_no_llega_al_modelo(datos, tipo, motivo):
    with pytest.raises(archivo.ErrorArchivo) as e:
        archivo.abrir(datos, tipo)
    assert e.value.motivo == motivo


# QR ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("datos, tipo", [(facturas.foto(facturas.enlace_qr()), "image/jpeg"),
                                         (facturas.pdf(facturas.enlace_qr(), paginas=2), "application/pdf")])
def test_lee_el_qr_de_la_foto_y_del_pdf(datos, tipo):
    leido = qr.leer(archivo.abrir(datos, tipo).imagenes)
    assert leido == qr.DatosQR(facturas.CUIT, 3, 12345, date(2026, 12, 1), Decimal(1210000), "ARS", "factura", "A",
                               "76123456789012")


@pytest.mark.parametrize("texto", [
    "", "hola", "https://mercadopago.com.ar/qr?p=e30=", "https://afip.gob.ar.trucho.com/fe/qr/?p=e30=",
    "https://www.afip.gob.ar/fe/qr/", "https://www.afip.gob.ar/fe/qr/?p=%%%", "https://www.afip.gob.ar/fe/qr/?p=e30=",
    "https://www.afip.gob.ar/fe/qr/?p=W10=", facturas.enlace_qr(cuit=123), facturas.enlace_qr(ptoVta=None)])
def test_otro_qr_o_uno_roto_no_es_de_arca(texto):
    assert qr.interpretar(texto) is None


def test_qr_sin_los_iguales_del_final_y_de_arca():
    enlace = facturas.enlace_qr(moneda="DOL", tipoCmp=8, fecha="mal").rstrip("=").replace("afip", "arca")
    leido = qr.interpretar(enlace)
    assert (leido.moneda, leido.tipo, leido.letra, leido.fecha) == ("USD", "nota_credito", "B", None)


def test_el_qr_manda_y_avisa_si_no_coincide():
    leido = lectura(facturas.leida(numero=99, total=Decimal("1270000"), cuit_emisor=facturas.OTRO_CUIT),
                    enlace=facturas.enlace_qr())
    assert leido.comprobante == "A 0003-00012345" and leido.datos["total"] == 1210000
    assert leido.datos["cuit_emisor"] == facturas.CUIT
    assert leido.avisos == ("El total que leí es $ 1.270.000,00 y el QR dice $ 1.210.000,00.",
                            "El CUIT que leí es 33-69345023-9 y el QR dice 30-50001091-2.")


def test_una_nota_de_credito_por_el_qr_no_pasa_por_factura():
    assert lectura(facturas.leida(), enlace=facturas.enlace_qr(tipoCmp=3)).datos["tipo_documento"] == "nota_credito"


# Controles --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("cuit, vale", [(facturas.CUIT, True), (facturas.OTRO_CUIT, True), ("30500010913", False),
                                        ("35000109120", False), ("3050001091", False), (None, False), ("٣0500010912", False)])
def test_cuit(cuit, vale):
    assert controles.cuit_valido(cuit) is vale


def test_una_factura_que_cierra_no_tiene_avisos():
    leido = lectura(facturas.leida(facturas.renglon(importe=600000, precio_unitario=60000),
                                   facturas.renglon("Urea", cantidad=20, unidad="bolsa", contenido=50, contenido_unidad="kg",
                                                    precio_unitario=25000, descuento_pct=20, importe=400000)))
    assert leido.avisos == () and leido.qr is None


@pytest.mark.parametrize("cambios, aviso", [
    ({"cuit_emisor": "30-50001091-3"}, "El CUIT del proveedor (30500010913) no es válido"),
    ({"fecha": "2027-01-02"}, "La fecha de la factura es futura."),
    ({"total": Decimal("1310000")}, "El neto más los impuestos no da el total ($ 1.310.000,00)."),
    ({"neto": Decimal("1500000"), "iva": Decimal("315000"), "total": Decimal("1815000")},
     "Los productos suman $ 1.000.000,00 y la factura dice $ 1.500.000,00"),
    ({"renglones": [facturas.renglon(cantidad=70)]}, "Renglón 1, Glifosato 48%: la cantidad por el precio no da"),
    ({"renglones": [facturas.renglon(importe=None, precio_unitario=None)]}, "A algún producto no le pude leer el importe."),
])
def test_avisa_lo_que_no_cierra(cambios, aviso):
    avisos = lectura(facturas.leida(**cambios)).avisos
    assert len(avisos) == 1 and avisos[0].startswith(aviso), avisos


def test_las_percepciones_no_son_un_error():
    assert lectura(facturas.leida(otros_impuestos=Decimal(30000), total=Decimal(1240000))).avisos == ()


def test_el_combustible_puede_traer_todos_los_impuestos_en_el_renglon():
    """Estación de servicio: el importe es el total, con IVA, ITC y dióxido de carbono; la cantidad lleva tres decimales."""
    gasoil = facturas.renglon("Gasoil", categoria="combustible", unidad="l", contenido=None, contenido_unidad=None,
                              cantidad=5694.76, precio_unitario=87.8, importe=500000.02)
    leido = lectura(facturas.leida(gasoil, neto=339049.60, iva=71200.42, otros_impuestos=89750, total=500000.02))
    assert leido.avisos == () and controles.precios_con_iva(leido.datos) is True


def test_en_dolares_con_su_equivalente_en_pesos():
    """El dólar «a efectos impositivos» de una factura en dólares no cambia nada: ya está en dólares."""
    leido = lectura(facturas.leida(facturas.renglon(precio_unitario=140, importe=1400), moneda="USD", neto=1400, iva=294,
                                   total=1694, tipo_cambio=1593))
    de = pasar(leido)
    assert leido.avisos == () and de.extraido["moneda"] == "USD" and "tipo_cambio" not in de.factura
    assert de.extraido["items"][0]["precio"] == 1400


def test_el_precio_puede_ser_por_litro_y_el_bulto_por_bidon():
    assert lectura(facturas.leida(facturas.renglon(precio_unitario=5000))).avisos == ()


@pytest.mark.parametrize("cambios, con_iva", [
    ({}, False),
    ({"letra": "B", "precios_de_los_renglones": "no_se_sabe", "neto": None, "iva": None, "total": 1000000}, True),
    ({"letra": "B", "precios_de_los_renglones": "sin_iva", "neto": 826446.28, "iva": 173553.72, "total": 1000000}, True),
    ({"letra": "A", "precios_de_los_renglones": "con_iva"}, False),        # la cuenta le gana a lo que dijo el modelo
    ({"letra": "C", "precios_de_los_renglones": "con_iva", "neto": None, "iva": None, "total": 1000000}, False),
    ({"letra": None, "precios_de_los_renglones": "no_se_sabe", "neto": None, "iva": None, "total": 1000000}, None)])
def test_si_los_precios_traen_el_iva(cambios, con_iva):
    leido = lectura(facturas.leida(**cambios))
    assert controles.precios_con_iva(leido.datos) is con_iva
    assert leido.avisos == ()


def test_lo_que_no_se_lee_queda_vacio():
    leido = lectura({"tipo_documento": "factura", "legible": True, "precios_de_los_renglones": "no_se_sabe",
                     "fecha": "31/12", "numero": 0, "cuit_emisor": "--", "emisor": "  ",
                     "renglones": [{"descripcion": " ", "producto": ""}, {"descripcion": "UREA", "producto": ""}]})
    assert leido.comprobante is None
    assert all(leido.datos[campo] is None for campo in ("fecha", "numero", "cuit_emisor", "emisor", "total"))
    assert [r["producto"] for r in leido.datos["renglones"]] == ["UREA"]


def test_los_datos_como_texto_y_los_que_faltan_vacios():
    """Como contesta el modelo de verdad: todos los campos, con los números como texto."""
    como_texto = facturas.leida(facturas.renglon())
    vacia = {**dict.fromkeys(formato.CABECERA, ""), **{k: v if isinstance(v, (bool, list)) else str(v)
                                                       for k, v in como_texto.items()}}
    vacia["punto_venta"] = "0003"
    vacia["renglones"] = [{**dict.fromkeys(formato.RENGLON, ""), **{k: str(v) for k, v in r.items()}}
                          for r in como_texto["renglones"]]
    assert lectura(vacia) == lectura(como_texto)
    vacia["renglones"][0].update(cantidad="", unidad="", categoria="", importe="0")
    r = lectura(vacia).datos["renglones"][0]
    assert (r["cantidad"], r["unidad"], r["categoria"], r["importe"]) == (None, None, None, 0)


def test_el_modelo_recibe_el_archivo_antes_que_el_pedido():
    pedidos = []
    lectura(facturas.leida(), nota="la del glifo", pedidos=pedidos)
    _, contenido, _ = pedidos[0]
    assert [b["type"] for b in contenido] == ["image", "text"] and "«la del glifo»" in contenido[1]["text"]


# De la factura a la compra ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("cambios, cantidad, unidad, kg", [
    ({}, 200, "l", None),
    ({"cantidad": 200, "unidad": "l", "contenido": None, "contenido_unidad": None}, 200, "l", None),
    ({"cantidad": 200, "unidad": "l"}, 200, "l", None),                                   # ya venía en litros
    ({"contenido": None, "contenido_unidad": None}, None, None, None),                      # no dice de cuánto es el bidón
    ({"unidad": "unidad", "contenido": None, "contenido_unidad": None}, None, None, None),
    ({"categoria": "fertilizante", "unidad": "envase", "contenido": 1000, "contenido_unidad": "kg"}, 10000, "kg", None),
    ({"categoria": "semilla", "unidad": "bolsa", "contenido": 40, "contenido_unidad": "kg"}, 10, "bolsa", 40),
    ({"categoria": "semilla", "unidad": "bolsa", "contenido": None, "contenido_unidad": None}, 10, "bolsa", None),
    ({"categoria": "silobolsa", "contenido": 75, "contenido_unidad": "m"}, 10, "unidad", None),
    ({"categoria": "repuesto", "unidad": None, "contenido": None, "contenido_unidad": None}, 10, None, None)])
def test_cantidades(cambios, cantidad, unidad, kg):
    if cambios.get("categoria") == "repuesto":
        cantidad = 10
    item = pasar(lectura(facturas.leida(facturas.renglon(**cambios)))).extraido["items"][0]
    assert (item["cantidad"], item["unidad"], item["kg_por_bolsa"]) == (cantidad, unidad, kg)
    assert (item["precio"], item["precio_por"]) == (1000000, "total")


@pytest.mark.parametrize("descripcion, leyo, cambios, producto, activo", [
    ("MARCA (Glufosinato de Amonio 28%) x 20 LTS", "Marca", {}, "Marca 28%", "Glufosinato de Amonio 28%"),
    ("MARCA (Imazetapir 10.6%) x 20LTS", "Marca (Imazetapir 10.6%)", {}, "Marca 10,6%", "Imazetapir 10,6%"),
    ("MARCA 60 WG (Metsulfuron 60%) x KG", "Marca 60 WG", {}, "Marca 60 WG", "Metsulfuron 60%"),      # ya lo dice
    ("MARCA (Teflubenzuron 15%) x 1 LT", "Marca Teflubenzuron 15%", {}, "Marca 15%", "Teflubenzuron 15%"),
    ("MARCA 60 WG (Metsulfuron 60%)", "Marca 60 WG Metsulfuron 60%", {}, "Marca 60 WG", "Metsulfuron 60%"),
    ("HYBRID SF AGUARA6 G2 180K PS", "Hybrid SF Aguara6 G2 180K PS", {"categoria": "semilla"}, "Aguara6 G2", None),
    ("GIRASOL HIB. X 180K", "Girasol Hib. ADV5505 CL G2E 180K PS", {"categoria": "semilla"}, "Girasol ADV5505 CL G2E", None),
    ("GIRASOL HIB. X 180K", "Girasol Hib. ADV5505 180K PS", {"categoria": "semilla", "cultivo": "girasol"}, "ADV5505", None),
    ("SEM. VICIA VILLOSA MASSA x 25 kg", "Vicia Villosa Massa", {"categoria": "semilla", "cultivo": "vicia"},
     "Vicia Villosa Massa", None),                                              # un cultivo que no está en la lista se queda
    ("MARCA DUO (Alfacipermetrina 20% + Acetamiprid 10%)", "Marca Duo", {}, "Marca Duo", None),       # una mezcla
    ("GLIFOSATO 48% (ENV 20)", "Glifosato 48%", {}, "Glifosato 48%", None),
    ("SEMILLA (Germinación 90%)", "Semilla", {"categoria": "semilla"}, "Semilla", None)])
def test_la_concentracion_y_el_principio_activo_del_parentesis(descripcion, leyo, cambios, producto, activo):
    r = facturas.renglon(leyo, **{"descripcion": descripcion, **cambios})
    item = pasar(lectura(facturas.leida(r)), ("Girasol", "Maíz")).extraido["items"][0]
    assert (item["producto"], item["principio_activo"]) == (producto, activo)


def test_lo_bonificado_va_sin_precio():
    item = pasar(lectura(facturas.leida(facturas.renglon(importe=0, precio_unitario=0)))).extraido["items"][0]
    assert (item["precio"], item["precio_por"]) == (None, None)


def test_flete_y_gasoil_quedan_afuera():
    de = pasar(lectura(facturas.leida(facturas.renglon(), facturas.renglon("Flete", categoria="servicio"),
                                      facturas.renglon("Gasoil grado 2", categoria="combustible"))))
    assert [i["producto"] for i in de.extraido["items"]] == ["Glifosato 48%"]
    assert "Flete" in de.avisos[0] and "Gasoil grado 2" in de.avisos[1]


EN_DOLARES = {"total_en_dolares": Decimal("745.07"), "tipo_cambio": 1624}


def test_en_pesos_pero_se_paga_en_dolares():
    leido = lectura(facturas.leida(**EN_DOLARES))
    de = pasar(leido)
    assert leido.avisos == () and de.extraido["moneda"] == "USD"
    assert de.extraido["items"][0]["precio"] == Decimal("615.76")
    assert (de.factura["tipo_cambio"], de.factura["moneda"]) == ("1624", "ARS")


@pytest.mark.parametrize("cambios, aviso", [
    ({"tipo_cambio": None}, "no encontré el tipo de cambio"), ({"tipo_cambio": 1500}, "no da el total"),
    ({"total_en_dolares": None}, None)])                 # el dólar figura, pero no dice que se deba en dólares
def test_sin_la_cuenta_completa_queda_en_pesos(cambios, aviso):
    leido = lectura(facturas.leida(**{**EN_DOLARES, **cambios}))
    de = pasar(leido)
    assert de.extraido["moneda"] == "ARS" and de.extraido["items"][0]["precio"] == 1000000
    assert "tipo_cambio" not in de.factura
    assert leido.avisos == () if aviso is None else aviso in leido.avisos[0]


def test_un_cuit_mal_leido_no_se_guarda():
    assert pasar(lectura(facturas.leida(cuit_emisor="30500010913"))).factura["cuit"] is None


def test_resumen():
    assert resumen(lectura(facturas.leida())) == ("[factura] · A 0003-00012345 · Agro Prueba SA · martes 1/12/2026 · "
                                                  "GLIFOSATO 48% X 20 LTS · total $ 1.210.000,00")
