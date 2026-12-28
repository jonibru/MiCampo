"""Controles con reglas fijas sobre lo que leyó el modelo. No corrigen por su cuenta: avisan. La excepción es el QR de
ARCA, que se lee sin errores y por eso manda en lo que trae."""
import re
from datetime import date
from decimal import Decimal

from micampo.lector.qr import DatosQR

_PESOS_CUIT = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
_CENTAVOS = Decimal("0.05")         # lo que puede correr el redondeo de cada renglón
_POR_MIL = Decimal("0.001")
_ALICUOTAS = (Decimal("1.21"), Decimal("1.105"))


def cuit_valido(cuit: str | None) -> bool:
    """El último dígito del CUIT sale de los otros diez: casi todo error de lectura lo rompe."""
    if not cuit or not re.fullmatch(r"[0-9]{11}", cuit):
        return False
    resto = 11 - sum(int(d) * p for d, p in zip(cuit, _PESOS_CUIT, strict=False)) % 11
    return int(cuit[10]) == {11: 0, 10: 9}.get(resto, resto)


def con_guiones(cuit: str) -> str:
    return f"{cuit[:2]}-{cuit[2:10]}-{cuit[10]}"


def plata(valor: Decimal, moneda: str | None) -> str:
    entero, decimales = f"{abs(valor):,.2f}".split(".")
    signo = "-" if valor < 0 else ""
    return f"{signo}{'US$' if moneda == 'USD' else '$'} {entero.replace(',', '.')},{decimales}"


def parecidos(a: Decimal, b: Decimal, renglones: int = 1) -> bool:
    return abs(a - b) <= max(_CENTAVOS * max(renglones, 1), max(abs(a), abs(b)) * _POR_MIL)


def importe_del_renglon(r: dict) -> Decimal | None:
    """El importe que dice el papel o, si no está, cantidad por precio menos el descuento."""
    if r["importe"] is not None:
        return r["importe"]
    if r["cantidad"] is None or r["precio_unitario"] is None:
        return None
    return r["cantidad"] * r["precio_unitario"] * (1 - (r["descuento_pct"] or 0) / Decimal(100))


def suma_de_renglones(datos: dict) -> Decimal | None:
    """None si no hay renglones o a alguno le falta el importe."""
    importes = [importe_del_renglon(r) for r in datos["renglones"]]
    return None if not importes or None in importes else sum(importes, Decimal(0))


def precios_con_iva(datos: dict) -> bool | None:
    """Si los renglones traen el IVA adentro. Primero la cuenta, que no se equivoca; después lo que dijo el modelo y la
    letra. Una factura C no discrimina IVA: no hay nada que sacarle."""
    if datos["letra"] == "C":
        return False
    suma, neto, iva, total = suma_de_renglones(datos), datos["neto"], datos["iva"], datos["total"]
    n = len(datos["renglones"])
    if suma is not None and iva:
        if neto is not None and parecidos(suma, neto, n):
            return False
        # En el combustible el importe del renglón puede traer todos los impuestos, no solo el IVA.
        if total is not None and any(parecidos(suma, t, n) for t in (total - (datos["otros_impuestos"] or 0), total)):
            return True
    if datos["precios_de_los_renglones"] != "no_se_sabe":
        return datos["precios_de_los_renglones"] == "con_iva"
    return {"A": False, "M": False, "B": True}.get(datos["letra"])


def cambio_a_dolares(datos: dict) -> Decimal | None:
    """El tipo de cambio del papel, si la factura está en pesos y se paga en dólares. Solo si la cuenta cierra: un dólar que
    figura como dato, sin decir que se debe en dólares, no alcanza."""
    total, dolares, cambio = datos["total"], datos["total_en_dolares"], datos["tipo_cambio"]
    if datos["moneda"] != "ARS" or not total or not dolares or not cambio or cambio < 0:
        return None
    return cambio if parecidos(dolares * cambio, total) else None


def aplicar_qr(datos: dict, qr: DatosQR) -> tuple[dict, list[str]]:
    """Lo que trae el QR reemplaza a lo leído. Avisa si el total no coincide: puede ser un error de lectura o el QR de otro
    comprobante que salió en la foto."""
    avisos = []
    if qr.total is not None and datos["total"] is not None and not parecidos(qr.total, datos["total"]):
        moneda = qr.moneda or datos["moneda"]
        avisos.append(f"El total que leí es {plata(datos['total'], datos['moneda'])} y el QR dice {plata(qr.total, moneda)}.")
    if cuit_valido(datos["cuit_emisor"]) and datos["cuit_emisor"] != qr.cuit:
        avisos.append(f"El CUIT que leí es {con_guiones(datos['cuit_emisor'])} y el QR dice {con_guiones(qr.cuit)}.")
    del_qr = {"tipo_documento": qr.tipo, "letra": qr.letra, "cuit_emisor": qr.cuit, "punto_venta": qr.punto_venta,
              "numero": qr.numero, "fecha": qr.fecha, "moneda": qr.moneda, "total": qr.total, "cae": qr.cae}
    return {**datos, **{campo: valor for campo, valor in del_qr.items() if valor is not None}}, avisos


def _revisar_renglon(n: int, r: dict, moneda: str | None) -> str | None:
    cantidad, precio, importe = r["cantidad"], r["precio_unitario"], r["importe"]
    if cantidad is None or precio is None or not importe:
        return None
    con_descuento = precio * (1 - (r["descuento_pct"] or 0) / Decimal(100))
    # El precio puede ser por envase o por litro («10 bidones de 20 l a US$ 5 el litro»).
    cuentas = [cantidad * con_descuento]
    if r["contenido"]:
        cuentas.append(cuentas[0] * r["contenido"])
    if any(parecidos(cuenta * iva, importe) for cuenta in cuentas for iva in (Decimal(1), *_ALICUOTAS)):
        return None
    return (f"Renglón {n}, {r['producto']}: la cantidad por el precio no da {plata(importe, moneda)}. "
            "Fijate la cantidad.")


def revisar(datos: dict, hoy: date | None = None) -> list[str]:
    """Lo que no cierra, en palabras para la persona. Vacío si está todo bien."""
    avisos, moneda, n = [], datos["moneda"], len(datos["renglones"])
    if datos["cuit_emisor"] and not cuit_valido(datos["cuit_emisor"]):
        avisos.append(f"El CUIT del proveedor ({datos['cuit_emisor']}) no es válido: lo debo haber leído mal.")
    if hoy is not None and datos["fecha"] is not None and datos["fecha"] > hoy:
        avisos.append("La fecha de la factura es futura.")
    neto, iva, otros, total = datos["neto"], datos["iva"], datos["otros_impuestos"] or Decimal(0), datos["total"]
    if neto is not None and total is not None and not parecidos(neto + (iva or 0) + otros, total, 3):
        avisos.append(f"El neto más los impuestos no da el total ({plata(total, moneda)}).")
    if moneda == "ARS" and datos["total_en_dolares"] and cambio_a_dolares(datos) is None:
        motivo = "no encontré el tipo de cambio" if not datos["tipo_cambio"] else "la cuenta con su tipo de cambio no da el total"
        avisos.append(f"La factura se paga en dólares ({plata(datos['total_en_dolares'], 'USD')}), pero {motivo}: la dejo en pesos.")
    suma = suma_de_renglones(datos)
    if suma is None:
        if datos["renglones"]:
            avisos.append("A algún producto no le pude leer el importe.")
    else:
        if precios_con_iva(datos) or neto is None:
            esperado = None if total is None else total - otros
            if esperado is not None and not precios_con_iva(datos):
                esperado -= iva or 0
            elif total is not None and parecidos(suma, total, n):
                esperado = total
        else:
            esperado = neto
        if esperado is not None and not parecidos(suma, esperado, n):
            avisos.append(f"Los productos suman {plata(suma, moneda)} y la factura dice {plata(esperado, moneda)}: puede "
                          "faltar un renglón, haber un descuento al pie o estar mal leído un importe.")
    avisos += [a for k, r in enumerate(datos["renglones"], 1) if (a := _revisar_renglon(k, r, moneda))]
    return avisos
