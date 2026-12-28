"""Lee facturas reales con el lector del bot, para medir cuánto acierta antes de prenderlo (pedido del 28/12/2026).

No es parte del servicio: no se despliega y no escribe en la base. Cada factura es una llamada paga a Claude.

Carpeta de entrada (no se commitea: son datos de proveedores):

    facturas_prueba/
      01.jpg                 foto (.jpg, .png o .webp) o PDF
      fotos/02.jpg           también busca en las subcarpetas
      01.json                opcional: lo que dice la factura, revisado a mano, para contar los aciertos

Con ANTHROPIC_API_KEY en backend/.env o en el entorno, desde backend/:

    python -m herramientas.probar_facturas ../facturas_prueba
    python -m herramientas.probar_facturas ../facturas_prueba --modelo claude-haiku-5-5

La primera vez deja lo leído en <nombre>.leido.json. Corregí lo que esté mal, guardalo como <nombre>.json y volvé a correr:
compara dato por dato y dice en cuáles se equivoca.
"""
import argparse
import json
import mimetypes
import os
import pathlib
import sys
from decimal import Decimal

from micampo.bot.cargas.factura import CATEGORIAS
from micampo.lector.archivo import ErrorArchivo, abrir, se_puede_leer
from micampo.lector.lectura import leer

EXTRAS = ("descripcion", "categoria", "precios_de_los_renglones", "legible", "sin_entregar")     # no cuentan: no son datos del papel


def a_json(datos: dict) -> dict:
    """Como queda en el archivo: los importes y las fechas, como texto."""
    return json.loads(json.dumps(datos, default=lambda v: format(v.normalize(), "f") if isinstance(v, Decimal) else str(v)))


def comparar(leido: dict, bien: dict) -> tuple[int, list[str]]:
    """Cuántos datos había para acertar y cuáles salieron mal."""
    total, mal = 0, []

    def par(nombre, a, b):
        nonlocal total
        total += 1
        if (a.casefold() if isinstance(a, str) else a) != (b.casefold() if isinstance(b, str) else b):
            mal.append(f"{nombre}: leyó {a!r}, es {b!r}")

    for campo in bien:
        if campo != "renglones" and campo not in EXTRAS:
            par(campo, leido.get(campo), bien[campo])
    leidos, buenos = leido.get("renglones") or [], bien.get("renglones") or []
    par("cantidad de renglones", len(leidos), len(buenos))
    for n, (a, b) in enumerate(zip(leidos, buenos, strict=False), 1):
        for campo in b:
            if campo not in EXTRAS:
                par(f"renglón {n}, {campo}", a.get(campo), b[campo])
    return total, mal


def main(argv: list[str] | None = None) -> int:
    from micampo.bot.modelo_claude import MODELO, PRECIOS, ModeloClaude
    from micampo.config import cargar_env_local

    parser = argparse.ArgumentParser(description="Prueba el lector con facturas reales.")
    parser.add_argument("carpeta", type=pathlib.Path)
    parser.add_argument("--modelo", choices=sorted(PRECIOS), default=MODELO)
    args = parser.parse_args(argv)
    cargar_env_local()
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        print("Falta ANTHROPIC_API_KEY en backend/.env", file=sys.stderr)
        return 2
    archivos = [(a, t) for a in sorted(args.carpeta.rglob("*")) if se_puede_leer(t := mimetypes.guess_type(a.name)[0])]
    if not archivos:
        print("No hay fotos ni PDF en la carpeta.", file=sys.stderr)
        return 2
    modelo, costo, datos, errores = ModeloClaude(modelo=args.modelo), Decimal(0), 0, 0
    for archivo, tipo in archivos:
        try:
            lectura, uso = leer(abrir(archivo.read_bytes(), tipo), modelo.leer_documento, CATEGORIAS)
        except ErrorArchivo as e:
            print(f"{archivo.name}: no se puede abrir ({e.motivo})")
            continue
        costo += uso.costo_usd
        leido = a_json(lectura.datos)
        archivo.with_suffix(".leido.json").write_text(json.dumps(leido, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{archivo.name}: {lectura.comprobante or 'sin número'}, {len(leido['renglones'])} renglones, "
              f"{'con' if lectura.qr else 'sin'} QR, {uso.duracion_ms / 1000:.1f} s, US$ {uso.costo_usd:.4f}")
        for aviso in lectura.avisos:
            print(f"  aviso: {aviso}")
        revisado = archivo.with_suffix(".json")
        if revisado.exists():
            total, mal = comparar(leido, json.loads(revisado.read_text(encoding="utf-8")))
            datos, errores = datos + total, errores + len(mal)
            print(f"  {total - len(mal)} de {total} datos bien")
            for error in mal:
                print(f"  mal: {error}")
    print(f"\nTotal: US$ {costo:.4f}" + (f"; {datos - errores} de {datos} datos bien" if datos else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
