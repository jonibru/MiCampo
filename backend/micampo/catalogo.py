"""Importa el catálogo base de productos (RN-30, RF-36).

La lista se mantiene en la planilla de Google "Productos MiCampo", pestaña catalogo_producto.
Se descarga como CSV (Archivo → Descargar → Valores separados por comas, con esa pestaña abierta)
y se guarda en supabase/catalogo/catalogo_base.csv.

Uso (desde la carpeta backend):
    python -m micampo.catalogo ../supabase/catalogo/catalogo_base.csv            # solo muestra qué cambiaría
    python -m micampo.catalogo ../supabase/catalogo/catalogo_base.csv --aplicar  # lo carga

La conexión sale de DATABASE_ADMIN_URL (por defecto, el Supabase local). Hace falta un usuario
administrador, porque el backend (micampo_app) solo puede leer el catálogo.

Reglas:
  * Cada producto se identifica por su código: si existe se actualiza, si no se agrega.
  * Valida el archivo completo antes de escribir; si una fila está mal, no se carga ninguna.
  * Nunca borra ni desactiva por su cuenta: un producto que falta en la lista se informa y queda
    como está. Para darlo de baja, se destilda "activo" en la planilla.
  * Las columnas se leen por su nombre; las que no son de la base (nombre_visible, cultivo_nombre) se ignoran.
  * Todo ocurre en una sola transacción.
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import os
import sys
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path

import psycopg

OBLIGATORIAS = ["codigo", "nombre", "alias", "categoria", "unidad", "formulacion", "principio_activo",
                "concentracion_pct", "cultivo_id", "variedad", "kg_por_bolsa", "semillas_por_bolsa",
                "modelo", "precio_referencia_usd", "activo"]
OPCIONALES = ["tipo_repuesto", "rodado"]
DIGITO = {"herbicida": 1, "insecticida": 2, "fungicida": 3, "coadyuvante": 4,
          "fertilizante": 5, "semilla": 6, "repuesto": 7, "otro": 8, "silobolsa": 9}
POR_UNIDAD = {"repuesto", "silobolsa"}                  # siempre en 'unidad'; 'otro', en lo que corresponda
UNIDADES = {"l", "kg", "bolsa", "unidad", "m"}
FORMULACIONES = {"liquido": "liquido", "solido": "solido"}
TIPOS_REPUESTO = {"cubierta", "filtro", "correa", "otro"}
VERDADERO = {"true", "verdadero", "si", "1", "x"}
FALSO = {"false", "falso", "no", "0"}
URL_LOCAL = "postgresql://postgres:postgres@127.0.0.1:54322/postgres"

CAMPOS = ["nombre", "alias", "categoria", "unidad", "formulacion", "principio_activo", "concentracion_pct",
          "cultivo_id", "variedad", "kg_por_bolsa", "semillas_por_bolsa", "tipo_repuesto", "modelo", "rodado",
          "precio_referencia_usd", "activo"]


class CatalogoInvalido(Exception):
    def __init__(self, errores: list[str]):
        super().__init__("\n".join(errores))
        self.errores = errores


@dataclass
class Resultado:
    agregados: list[str] = field(default_factory=list)
    actualizados: list[str] = field(default_factory=list)
    sin_cambios: list[str] = field(default_factory=list)
    fuera_de_la_lista: list[str] = field(default_factory=list)


def _clave(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.strip().lower())
    return " ".join("".join(c for c in texto if not unicodedata.combining(c)).split())


# Decimales que guarda la base en cada columna: el importador redondea igual, así volver a importar
# el mismo archivo no marca cambios que no existen.
ESCALA = {"concentracion_pct": 3, "kg_por_bolsa": 2, "precio_referencia_usd": 4}
MILES = re.compile(r"^\d{1,3}([.,]\d{3})+$")


def _decimal(valor: str, columna: str, linea: int, errores: list[str]) -> Decimal | None:
    valor = valor.strip()
    if not valor:
        return None
    # Acepta 1234.56, 1234,56, 1,234.56 y 1.234,56: el último separador es el decimal.
    if "," in valor and "." in valor:
        decimal_sep = "," if valor.rfind(",") > valor.rfind(".") else "."
        miles = "." if decimal_sep == "," else ","
        valor = valor.replace(miles, "").replace(decimal_sep, ".")
    elif "," in valor:
        valor = valor.replace(",", ".")
    try:
        numero = Decimal(valor)
    except InvalidOperation:
        errores.append(f"línea {linea}: {columna} no es un número ('{valor}')")
        return None
    if not numero.is_finite():
        errores.append(f"línea {linea}: {columna} no es un número ('{valor}')")
        return None
    if columna in ESCALA:
        numero = numero.quantize(Decimal(1).scaleb(-ESCALA[columna]))
    if numero < 0:
        errores.append(f"línea {linea}: {columna} no puede ser negativo")
    return numero


def _entero(valor: str, columna: str, linea: int, errores: list[str], miles: bool = True) -> int | None:
    valor = valor.strip()
    if miles and MILES.match(valor):  # 80.000 o 80,000 semillas por bolsa son ochenta mil
        valor = valor.replace(".", "").replace(",", "")
    numero = _decimal(valor, columna, linea, errores)
    if numero is None:
        return None
    if numero != numero.to_integral_value():
        errores.append(f"línea {linea}: {columna} tiene que ser un número entero ('{valor}')")
        return None
    return int(numero)


def _alias(valor: str) -> list[str]:
    vistos, lista = set(), []
    for parte in re.split(r"[;\n\r]", valor):
        alias = " ".join(parte.split())
        if alias and _clave(alias) not in vistos:
            vistos.add(_clave(alias))
            lista.append(alias)
    return lista


def leer_csv(ruta: Path) -> list[dict]:
    # utf-8-sig: acepta el CSV que guarda Excel. Acepta coma o punto y coma como separador.
    # Se lee como archivo (no línea por línea) para respetar celdas con varias líneas.
    texto = ruta.read_text(encoding="utf-8-sig")
    primera = texto.splitlines()[0] if texto.strip() else ""
    dialecto = csv.Sniffer().sniff(primera, delimiters=",;") if primera else csv.excel
    return list(csv.DictReader(io.StringIO(texto, newline=""), dialect=dialecto))


def nombre_visible(f: dict) -> str:
    if f["concentracion_pct"] is None:
        return f["nombre"]
    return f"{f['nombre']} {str(f['concentracion_pct'].normalize()).replace('.', ',')}%"


def validar(filas: list[dict], cultivos: dict[int, str]) -> list[dict]:
    """Devuelve las filas listas para cargar o lanza CatalogoInvalido con todos los errores juntos.

    cultivos: código del cultivo (1 soja ... 7 algodón) → id en la base.
    """
    errores: list[str] = []
    if filas:
        faltan = [c for c in OBLIGATORIAS if c not in filas[0]]
        if faltan:
            raise CatalogoInvalido([f"faltan columnas: {', '.join(faltan)}"])
    limpias, codigos, identidades = [], {}, {}
    for i, fila in enumerate(filas, start=2):  # la línea 1 es el encabezado
        f = {c: (fila.get(c) or "").strip() for c in OBLIGATORIAS + OPCIONALES}
        if not f["codigo"] and not f["nombre"]:
            continue  # fila vacía (la planilla exporta las casillas de "activo" de filas sin datos)
        nombre = " ".join(f["nombre"].split())
        categoria, unidad = f["categoria"].lower(), f["unidad"].lower()
        tipo = f["tipo_repuesto"].lower()

        codigo = _entero(f["codigo"], "codigo", i, errores, miles=False)
        if codigo is None and not f["codigo"]:
            errores.append(f"línea {i}: falta el código")
        if not nombre:
            errores.append(f"línea {i}: falta el nombre")
        if categoria not in DIGITO:
            errores.append(f"línea {i}: categoría '{f['categoria']}' inválida (válidas: {', '.join(DIGITO)})")
        elif codigo is not None and (codigo < 1001 or codigo > 9999 or codigo // 1000 != DIGITO[categoria]
                                     or codigo % 1000 == 0):
            errores.append(f"línea {i}: el código {codigo} no corresponde a {categoria} "
                           f"(los de {categoria} van del {DIGITO[categoria]}001 al {DIGITO[categoria]}999)")
        if codigo is not None:
            if codigo in codigos:
                errores.append(f"línea {i}: el código {codigo} está repetido (ya aparece en la línea {codigos[codigo]})")
            else:
                codigos[codigo] = i
        if unidad not in UNIDADES:
            errores.append(f"línea {i}: unidad '{f['unidad']}' inválida (válidas: {', '.join(sorted(UNIDADES))})")
        if (categoria == "semilla") != (unidad == "bolsa"):
            errores.append(f"línea {i}: las semillas van en 'bolsa' y solo las semillas")
        if categoria in POR_UNIDAD and unidad != "unidad":
            errores.append(f"línea {i}: los repuestos y las silobolsas van en 'unidad'")
        elif unidad == "unidad" and categoria not in (*POR_UNIDAD, "otro"):
            errores.append(f"línea {i}: en 'unidad' van solo los repuestos, las silobolsas y los otros")
        elif unidad == "m" and categoria != "otro":
            errores.append(f"línea {i}: en 'm' (metros) van solo los otros")

        formulacion = None
        if f["formulacion"]:
            formulacion = FORMULACIONES.get(_clave(f["formulacion"]))
            if formulacion is None:
                errores.append(f"línea {i}: formulación '{f['formulacion']}' inválida (válidas: líquido, sólido)")

        concentracion = _decimal(f["concentracion_pct"], "concentracion_pct", i, errores)
        if concentracion is not None and not (0 < concentracion <= 100):
            errores.append(f"línea {i}: la concentración tiene que estar entre 0 y 100")
        precio = _decimal(f["precio_referencia_usd"], "precio_referencia_usd", i, errores)
        kg = _decimal(f["kg_por_bolsa"], "kg_por_bolsa", i, errores)
        semillas = _entero(f["semillas_por_bolsa"], "semillas_por_bolsa", i, errores)

        cultivo_id = None
        if categoria == "semilla":
            if not kg:
                errores.append(f"línea {i}: una semilla necesita kg_por_bolsa")
            cod_cultivo = _entero(f["cultivo_id"], "cultivo_id", i, errores)
            cultivo_id = cultivos.get(cod_cultivo) if cod_cultivo is not None else None
            if cultivo_id is None:
                errores.append(f"línea {i}: cultivo '{f['cultivo_id']}' desconocido "
                               f"(códigos válidos: {', '.join(str(c) for c in sorted(cultivos))})")
        elif kg is not None or semillas is not None or f["cultivo_id"] or f["variedad"]:
            errores.append(f"línea {i}: cultivo, variedad, kg_por_bolsa y semillas_por_bolsa son solo para semillas")

        if categoria == "repuesto":
            if tipo not in TIPOS_REPUESTO:
                errores.append(f"línea {i}: tipo_repuesto '{f['tipo_repuesto']}' inválido "
                               f"(válidos: {', '.join(sorted(TIPOS_REPUESTO))})")
            if not f["modelo"]:
                errores.append(f"línea {i}: un repuesto necesita modelo")
            if (tipo == "cubierta") != bool(f["rodado"]):
                errores.append(f"línea {i}: el rodado va solo en las cubiertas, y toda cubierta lo lleva")
        elif tipo or f["rodado"]:
            errores.append(f"línea {i}: tipo_repuesto y rodado son solo para repuestos")

        activo_txt = _clave(f["activo"])
        if activo_txt and activo_txt not in VERDADERO | FALSO:
            errores.append(f"línea {i}: activo tiene que ser TRUE o FALSE ('{f['activo']}')")

        limpia = {
            "codigo": codigo, "nombre": nombre, "alias": _alias(f["alias"]), "categoria": categoria,
            "unidad": unidad, "formulacion": formulacion, "principio_activo": f["principio_activo"] or None,
            "concentracion_pct": concentracion, "cultivo_id": cultivo_id,
            "variedad": (f["variedad"] or None) if categoria == "semilla" else None,
            "kg_por_bolsa": kg if categoria == "semilla" else None,
            "semillas_por_bolsa": semillas if categoria == "semilla" else None,
            "tipo_repuesto": tipo or None, "modelo": f["modelo"] or None, "rodado": f["rodado"] or None,
            "precio_referencia_usd": precio, "activo": activo_txt not in FALSO,
        }
        # Lo que no se repite: nombre + concentración + formulación (insumos y semillas); tipo + modelo + rodado + nombre (repuestos).
        if categoria == "repuesto":
            identidad = ("repuesto", tipo, _clave(f["modelo"]), _clave(f["rodado"]), _clave(nombre))
        else:
            identidad = ("insumo", _clave(nombre), concentracion, formulacion)
        if nombre and identidad in identidades:
            errores.append(f"línea {i}: '{nombre_visible(limpia)}' está repetido (ya aparece en la línea {identidades[identidad]})")
        else:
            identidades[identidad] = i
        limpias.append(limpia)
    if errores:
        raise CatalogoInvalido(errores)
    return limpias


def importar(conn: psycopg.Connection, filas: list[dict], aplicar: bool) -> Resultado:
    """Carga las filas en una transacción. Si aplicar es False, la revierte y solo informa."""
    res = Resultado()
    cultivos = {c: i for i, c in conn.execute("select id, codigo from cultivo").fetchall()}
    limpias = validar(filas, cultivos)
    with conn.transaction() as tx:
        existentes = {r[0]: r for r in conn.execute(
            f"select codigo, id, {', '.join(CAMPOS)} from catalogo_producto").fetchall()}
        en_lista = set()
        # Los nombres que cambian pasan primero por un nombre provisorio: así se pueden intercambiar dos
        # nombres en la misma importación sin chocar con la regla de que no se repiten.
        for f in limpias:
            actual = existentes.get(f["codigo"])
            if actual is not None and actual[2] != f["nombre"]:
                conn.execute("update catalogo_producto set nombre = %s where id = %s",
                             (f"~provisorio {f['codigo']}", actual[1]))
        for f in limpias:
            en_lista.add(f["codigo"])
            actual = existentes.get(f["codigo"])
            valores = [f[c] for c in CAMPOS]
            etiqueta = f"{f['codigo']} {nombre_visible(f)}"
            if actual is None:
                conn.execute(
                    f"insert into catalogo_producto (codigo, {', '.join(CAMPOS)}) "
                    f"values (%s, {', '.join(['%s'] * len(CAMPOS))})",
                    [f["codigo"], *valores])
                res.agregados.append(etiqueta)
            elif list(actual[2:]) != valores:
                conn.execute(
                    f"update catalogo_producto set {', '.join(c + ' = %s' for c in CAMPOS)} where id = %s",
                    [*valores, actual[1]])
                res.actualizados.append(etiqueta)
            else:
                res.sin_cambios.append(etiqueta)
        for codigo, actual in sorted(existentes.items()):
            if codigo not in en_lista:
                res.fuera_de_la_lista.append(f"{codigo} {actual[2]}")
        if not aplicar:
            raise psycopg.Rollback(tx)
    return res


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Importa el catálogo base de productos desde un CSV.")
    parser.add_argument("csv", type=Path)
    parser.add_argument("--aplicar", action="store_true", help="cargar los cambios (sin esto, solo los muestra)")
    parser.add_argument("--url", default=os.environ.get("DATABASE_ADMIN_URL", URL_LOCAL))
    args = parser.parse_args(argv)
    try:
        with psycopg.connect(args.url) as conn:
            res = importar(conn, leer_csv(args.csv), args.aplicar)
    except CatalogoInvalido as e:
        print("El catálogo tiene errores; no se cargó nada:", file=sys.stderr)
        for error in e.errores:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print(f"Agregados: {len(res.agregados)}  Actualizados: {len(res.actualizados)}  "
          f"Sin cambios: {len(res.sin_cambios)}  En la base pero no en la lista: {len(res.fuera_de_la_lista)}")
    for titulo, lista in (("agregado", res.agregados), ("actualizado", res.actualizados),
                          ("no está en la lista (no se tocó)", res.fuera_de_la_lista)):
        for etiqueta in lista:
            print(f"  {titulo}: {etiqueta}")
    if not args.aplicar:
        print("\nNo se cargó nada. Para cargarlo, repetí el comando con --aplicar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
