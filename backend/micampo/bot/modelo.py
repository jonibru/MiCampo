"""Interfaces intercambiables del modelo de lenguaje y de la transcripción (RB-04, RNF-13).

El modelo solo clasifica el mensaje y extrae datos en un esquema fijo. No ve la base (solo un contexto armado por el
sistema: la fecha, los nombres de lotes y campos y la charla reciente), no arma consultas y no escribe: lo que devuelve es un borrador que el sistema valida con reglas fijas (RB-05, RB-06, RB-17).
"""
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal, Protocol

TIPOS_CARGA = ("lluvia", "compra", "labor", "combustible", "silobolsa", "uso", "aplicacion", "orden", "orden_hecha", "cosecha", "envio",
               "venta", "alquiler_grano", "ajuste_grano", "silobolsa_vacia", "otra_carga")


class ErrorModelo(Exception):
    """El proveedor no devolvió una respuesta usable (caído, rechazo, respuesta cortada). El texto es corto y sin el
    cuerpo de la respuesta; `estado` es el HTTP, si lo hubo (micampo.bot.errores)."""

    def __init__(self, detalle: str, estado: int | None = None):
        super().__init__(detalle)
        self.detalle = detalle
        self.estado = estado


@dataclass
class Uso:
    """Lo que costó una o más llamadas, para las métricas del mensaje (RNF-12)."""
    proveedor: str = ""
    modelo: str = ""
    tokens_entrada: int = 0
    tokens_salida: int = 0
    costo_usd: Decimal = Decimal("0")
    duracion_ms: int = 0

    def sumar(self, otro: "Uso") -> "Uso":
        return Uso(otro.proveedor or self.proveedor, otro.modelo or self.modelo,
                   self.tokens_entrada + otro.tokens_entrada, self.tokens_salida + otro.tokens_salida,
                   self.costo_usd + otro.costo_usd, self.duracion_ms + otro.duracion_ms)


@dataclass(frozen=True)
class FragmentoCarga:
    tipo: str            # uno de TIPOS_CARGA
    fragmento: str       # la parte del mensaje que habla de esta carga


@dataclass(frozen=True)
class Clasificacion:
    intencion: Literal["carga", "consulta", "modificar", "ayuda", "otro"]
    cargas: list[FragmentoCarga] = field(default_factory=list)


class ModeloLenguaje(Protocol):
    version_prompt: str
    version_modelos: str

    def clasificar(self, texto: str, contexto: str | None = None) -> tuple[Clasificacion, Uso]:
        """Carga, consulta u otra cosa; si es carga, una entrada por cada carga del mensaje (RB-05). `contexto`
        (micampo.bot.contexto): la fecha, los lotes y la charla reciente, para entender el mensaje; no es parte de él."""
        ...

    def extraer(self, tipo: str, texto: str, actual: dict | None = None,
                pregunta: str | None = None, contexto: str | None = None) -> tuple[dict, Uso]:
        """Datos de una carga en el esquema fijo de su tipo. Con `actual`, el texto es una corrección: devuelve
        solo lo que cambia y None en el resto (RB-08, HU-02). Con `pregunta` (lo último que preguntó el bot), el
        texto es la respuesta a esa pregunta y vienen además "accion" ("responde", "cancelar", "ayuda" o
        "no_se_entiende", más "confirmar" y "otra_cosa") y "opcion" (el número elegido de una lista de la pregunta, o None). El sistema decide qué
        hacer con eso; el modelo nunca confirma una carga."""
        ...

    def elegir_consulta(self, texto: str, contexto: str | None = None) -> tuple[dict, Uso]:
        """Cuál consulta del conjunto fijo y con qué parámetros (RB-17). No responde: el sistema calcula."""
        ...

    def elegir_cargas(self, texto: str, cargas: list[str], modo: Literal["pendientes", "cargadas"],
                      contexto: str | None = None) -> tuple[dict, Uso]:
        """A qué cargas de una lista numerada se refiere el mensaje y qué quiere hacer (decisiones del 17/12/2026).
        "pendientes": las que se confirman juntas; accion es "confirmar", "cancelar", "corregir", "quitar",
        "otra_cosa" o "no_se_entiende". "cargadas": las últimas que ya cargó; accion es "corregir", "anular" o
        "no_se_sabe". "cargas": los números elegidos (desde 1). El sistema revisa los números y decide."""
        ...

    def leer_documento(self, sistema: str, contenido: list[dict], esquema: dict) -> tuple[dict, Uso]:
        """Los datos de una foto o un PDF en `esquema`. Las instrucciones y los controles son de micampo.lector."""
        ...


class Transcriptor(Protocol):
    version: str

    def transcribir(self, audio: bytes, tipo_mime: str, palabras_clave: list[str] | None = None) -> tuple[str, Uso]:
        """El texto del audio. `palabras_clave`: nombres que conviene escribir bien (lotes, campos, productos)."""
        ...
