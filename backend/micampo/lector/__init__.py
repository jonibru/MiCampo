"""Lector de documentos: de una foto o un PDF a datos controlados, sin tocar ninguna base.

Sirve para cualquier proyecto: no importa nada del resto de Mi Campo (lo cuida tests/unit/test_lector.py). Quien lo usa
pone la llamada al modelo y las categorías de sus productos, y decide qué hace con el resultado.

    archivo.abrir      controla el archivo y lo deja listo para el modelo
    qr.leer            el QR de ARCA, si el comprobante lo trae
    lectura.leer       junta todo: QR, modelo y controles
    controles          CUIT, sumas, renglones y diferencias con el QR

El modelo solo transcribe. Lo que se puede controlar con una cuenta se controla acá, y lo que no cierra vuelve como aviso
para que lo mire una persona.
"""
