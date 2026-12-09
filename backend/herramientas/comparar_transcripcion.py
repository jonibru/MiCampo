"""Compara servicios de transcripción con audios reales del campo (RB-04, RNF-13).

No es parte del servicio: no se despliega (el Dockerfile copia solo micampo/) y no escribe en la base.
Manda cada audio a ElevenLabs Scribe v3 y a OpenAI gpt-transcribe, compara lo que devuelven con lo que
dice el audio (escrito a mano) y muestra cuál se equivoca menos.

Carpeta de entrada (no se commitea: los audios son datos personales):

    audios_prueba/
      01.ogg                 audio de WhatsApp (.ogg, .opus, .m4a, .mp3 o .wav)
      01.txt                 lo que dice el audio, escrito a mano, con los números en dígitos
      02.opus
      02.txt
      ...
      palabras_clave.txt     opcional: una por línea (lotes, productos, cultivos)

Claves en backend/.env o en el entorno: OPENAI_API_KEY y ELEVENLABS_API_KEY.

    python -m herramientas.comparar_transcripcion ../audios_prueba
    python -m herramientas.comparar_transcripcion ../audios_prueba --sin-palabras-clave   # para medir cuánto ayudan

Deja resultados.csv en la carpeta de los audios, con el texto de cada servicio para revisarlo a mano.
"""
import argparse
import csv
import json
import mimetypes
import os
import pathlib
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass

EXTENSIONES = (".ogg", ".opus", ".m4a", ".mp3", ".wav")

# Contexto fijo para gpt-transcribe: describe la situación, no pide nada.
CONTEXTO = ("Audio de WhatsApp de un productor agropecuario argentino que carga en el sistema lluvias, siembras, "
            "pulverizaciones, fertilizaciones, carpidas y compras de gasoil, con lotes, productos, dosis y hectáreas.")


# ---------------------------------------------------------------- comparación de textos

def normalizar(texto: str) -> list[str]:
    """Palabras comparables: minúsculas, sin tildes ni signos, con la coma decimal como punto ("2,5" = "2.5")."""
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"(?<=\d)[.,](?=\d)", "#", texto)        # protege el separador decimal
    texto = re.sub(r"[^\w#]+", " ", texto).replace("#", ".")
    return texto.split()


def tasa_de_error(referencia: str, hipotesis: str) -> float:
    """WER: palabras cambiadas, faltantes o sobrantes, sobre las palabras de la referencia."""
    ref, hip = normalizar(referencia), normalizar(hipotesis)
    if not ref:
        return 0.0 if not hip else 1.0
    fila_anterior = list(range(len(hip) + 1))
    for i, palabra in enumerate(ref, start=1):
        fila = [i] + [0] * len(hip)
        for j, otra in enumerate(hip, start=1):
            fila[j] = min(fila_anterior[j] + 1, fila[j - 1] + 1, fila_anterior[j - 1] + (palabra != otra))
        fila_anterior = fila
    return fila_anterior[-1] / len(ref)


def _contiene(palabras: list[str], frase: list[str]) -> bool:
    n = len(frase)
    return n > 0 and any(palabras[i:i + n] == frase for i in range(len(palabras) - n + 1))


def palabras_clave(referencia: str, hipotesis: str, claves: list[str]) -> tuple[int, int, int]:
    """(dichas, acertadas, inventadas): cuántas claves dice el audio, cuántas aparecen bien en la transcripción
    y cuántas aparecen en la transcripción sin que el audio las diga (el riesgo de pasarle claves al modelo)."""
    ref, hip = normalizar(referencia), normalizar(hipotesis)
    dichas = acertadas = inventadas = 0
    for clave in claves:
        frase = normalizar(clave)
        en_ref, en_hip = _contiene(ref, frase), _contiene(hip, frase)
        dichas += en_ref
        acertadas += en_ref and en_hip
        inventadas += en_hip and not en_ref
    return dichas, acertadas, inventadas


# ---------------------------------------------------------------- llamadas a los servicios

def _formulario(campos: list[tuple[str, str]], archivo: tuple[str, bytes, str]) -> tuple[bytes, str]:
    limite = uuid.uuid4().hex
    partes = []
    for nombre, valor in campos:
        partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="{nombre}"\r\n\r\n{valor}\r\n'.encode())
    nombre_archivo, datos, tipo = archivo
    partes.append(f'--{limite}\r\nContent-Disposition: form-data; name="file"; filename="{nombre_archivo}"\r\n'
                  f"Content-Type: {tipo}\r\n\r\n".encode() + datos + b"\r\n")
    partes.append(f"--{limite}--\r\n".encode())
    return b"".join(partes), f"multipart/form-data; boundary={limite}"


def _post(url: str, cabeceras: dict, campos: list[tuple[str, str]], archivo: tuple[str, bytes, str]) -> dict:
    cuerpo, tipo = _formulario(campos, archivo)
    pedido = urllib.request.Request(url, data=cuerpo, method="POST", headers={**cabeceras, "Content-Type": tipo})
    try:
        with urllib.request.urlopen(pedido, timeout=120) as respuesta:
            return json.loads(respuesta.read())
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:500]}") from e


def _archivo(ruta: pathlib.Path) -> tuple[str, bytes, str]:
    # Los audios de WhatsApp exportados vienen como .opus; son Ogg por dentro y así se mandan.
    nombre = ruta.with_suffix(".ogg").name if ruta.suffix == ".opus" else ruta.name
    return nombre, ruta.read_bytes(), mimetypes.guess_type(nombre)[0] or "application/octet-stream"


def transcribir_openai(ruta: pathlib.Path, claves: list[str]) -> str:
    campos = [("model", "gpt-transcribe"), ("prompt", CONTEXTO), ("languages[]", "es")]
    campos += [("keywords[]", c) for c in claves]
    datos = _post("https://api.openai.com/v1/audio/transcriptions",
                  {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"}, campos, _archivo(ruta))
    return datos["text"]


def transcribir_elevenlabs(ruta: pathlib.Path, claves: list[str]) -> str:
    campos = [("model_id", "scribe_v3"), ("language_code", "es"), ("numbers_format", "digits"),
              ("tag_audio_events", "false")]
    campos += [("keyterms", c) for c in claves]
    datos = _post("https://api.elevenlabs.io/v1/speech-to-text",
                  {"xi-api-key": os.environ["ELEVENLABS_API_KEY"]}, campos, _archivo(ruta))
    return datos["text"]


SERVICIOS = {"scribe_v3": transcribir_elevenlabs, "gpt_transcribe": transcribir_openai}


# ---------------------------------------------------------------- corrida

@dataclass
class Resultado:
    audio: str
    servicio: str
    texto: str
    error_wer: float | None
    claves_dichas: int
    claves_acertadas: int
    claves_inventadas: int
    segundos: float
    fallo: str = ""


def leer_claves(carpeta: pathlib.Path) -> list[str]:
    ruta = carpeta / "palabras_clave.txt"
    if not ruta.exists():
        return []
    claves = [linea.strip() for linea in ruta.read_text(encoding="utf-8").splitlines()]
    return [c for c in claves if c and not c.startswith("#")]


def pares(carpeta: pathlib.Path) -> list[tuple[pathlib.Path, str]]:
    """Cada audio con su referencia. Avisa de los audios sin .txt en vez de ignorarlos en silencio."""
    encontrados = []
    for audio in sorted(p for p in carpeta.iterdir() if p.suffix.lower() in EXTENSIONES):
        referencia = audio.with_suffix(".txt")
        if not referencia.exists():
            print(f"  Aviso: {audio.name} no tiene {referencia.name}; se saltea.", file=sys.stderr)
            continue
        encontrados.append((audio, referencia.read_text(encoding="utf-8").strip()))
    return encontrados


def correr(carpeta: pathlib.Path, usar_claves: bool) -> list[Resultado]:
    claves = leer_claves(carpeta)
    enviadas = claves if usar_claves else []
    resultados = []
    for audio, referencia in pares(carpeta):
        for nombre, transcribir in SERVICIOS.items():
            inicio = time.monotonic()
            try:
                texto = transcribir(audio, enviadas)
            except Exception as e:  # noqa: BLE001  (se anota y se sigue con el resto)
                resultados.append(Resultado(audio.name, nombre, "", None, 0, 0, 0, time.monotonic() - inicio, str(e)))
                print(f"  {audio.name} · {nombre}: FALLÓ ({e})", file=sys.stderr)
                continue
            segundos = time.monotonic() - inicio
            dichas, acertadas, inventadas = palabras_clave(referencia, texto, claves)
            resultados.append(Resultado(audio.name, nombre, texto, tasa_de_error(referencia, texto),
                                        dichas, acertadas, inventadas, segundos))
            print(f"  {audio.name} · {nombre}: {tasa_de_error(referencia, texto):.1%} de error, {segundos:.1f} s")
    return resultados


def resumen(resultados: list[Resultado]) -> str:
    lineas = [f"{'Servicio':<16}{'Error':>8}{'Claves bien':>14}{'Inventadas':>12}{'Seg. prom.':>12}{'Fallos':>8}"]
    for nombre in SERVICIOS:
        propios = [r for r in resultados if r.servicio == nombre]
        ok = [r for r in propios if r.error_wer is not None]
        if not propios:
            continue
        error = sum(r.error_wer for r in ok) / len(ok) if ok else float("nan")
        dichas = sum(r.claves_dichas for r in ok)
        acertadas = sum(r.claves_acertadas for r in ok)
        claves = f"{acertadas}/{dichas}" if dichas else "-"
        segundos = sum(r.segundos for r in ok) / len(ok) if ok else float("nan")
        lineas.append(f"{nombre:<16}{error:>8.1%}{claves:>14}{sum(r.claves_inventadas for r in ok):>12}"
                      f"{segundos:>12.1f}{len(propios) - len(ok):>8}")
    return "\n".join(lineas)


def guardar(resultados: list[Resultado], ruta: pathlib.Path) -> None:
    with ruta.open("w", newline="", encoding="utf-8") as f:
        escritor = csv.writer(f)
        escritor.writerow(["audio", "servicio", "error_wer", "claves_dichas", "claves_acertadas",
                           "claves_inventadas", "segundos", "fallo", "texto"])
        for r in resultados:
            escritor.writerow([r.audio, r.servicio, "" if r.error_wer is None else f"{r.error_wer:.4f}",
                               r.claves_dichas, r.claves_acertadas, r.claves_inventadas, f"{r.segundos:.2f}",
                               r.fallo, r.texto])


def main(argv: list[str] | None = None) -> int:
    from micampo.config import cargar_env_local

    parser = argparse.ArgumentParser(description="Compara Scribe v3 y gpt-transcribe con audios reales.")
    parser.add_argument("carpeta", type=pathlib.Path)
    parser.add_argument("--sin-palabras-clave", action="store_true",
                        help="no les pasa las palabras clave (para medir cuánto ayudan)")
    args = parser.parse_args(argv)

    cargar_env_local()
    faltan = [v for v in ("OPENAI_API_KEY", "ELEVENLABS_API_KEY") if not os.environ.get(v, "").strip()]
    if faltan:
        print(f"Faltan claves en backend/.env: {', '.join(faltan)}", file=sys.stderr)
        return 2
    if not args.carpeta.is_dir():
        print(f"No existe la carpeta {args.carpeta}", file=sys.stderr)
        return 2

    resultados = correr(args.carpeta, usar_claves=not args.sin_palabras_clave)
    if not resultados:
        print("No hay audios con su .txt en la carpeta.", file=sys.stderr)
        return 2
    sufijo = "_sin_claves" if args.sin_palabras_clave else ""
    destino = args.carpeta / f"resultados{sufijo}.csv"
    guardar(resultados, destino)
    print()
    print(resumen(resultados))
    print(f"\nDetalle con el texto de cada servicio: {destino}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
