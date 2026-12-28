"""Tipos de carga del bot. Cada uno sabe armar su borrador, revisarlo con reglas fijas, mostrarlo y ejecutarlo.

Los datos del borrador se guardan en mensaje_bot.borrador como JSON (fechas e importes como texto), así el estado
de la conversación vive en la base y no en la memoria del modelo ni del servidor.

`revisar` puede completar en los datos lo que resuelve contra la base (el id del lote o del producto elegido, las
opciones de una lista numerada): queda guardado con el borrador y se muestra en la confirmación (RB-26).
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol
from uuid import UUID

import psycopg


@dataclass
class Revision:
    """Lo que falta o está mal en un borrador, y los avisos que no frenan la carga (RB-08, RB-29)."""
    falta: str | None = None          # campo a preguntar
    error: str | None = None          # por qué se pregunta (dato inválido)
    avisos: list[str] = field(default_factory=list)
    detalle: list[str] = field(default_factory=list)   # lo calculado para la confirmación (ciclo, costo según rol)
    hecho: object | None = None       # cómo quedaría la carga según la base (para juntar varias en un solo bloque)
    cambio: str | None = None         # qué cambió la revisión de lo que ya se había mostrado: el "Sí" no alcanza (RB-07)
    opciones: list[tuple[str, str]] = field(default_factory=list)   # (id, título) de los botones, hasta 3
    aclarar_servicio: bool = False    # va con el valor de la máquina propia: vale decir que se puede cambiar (28/12/2026)
    cambios: list = field(default_factory=list)        # lo que cambia de una labor ya cargada (operaciones.labores.Cambio)


class TipoCarga(Protocol):
    tipo: str
    tabla: str                        # donde queda la carga (para deshacerla, RB-10)
    nombre: str                       # para "Listo, cargué la lluvia"
    titulo: str                       # para "La carga anterior (lluvia: ...) se venció"
    ejemplo_correccion: str           # "«fueron 25 mm» o «fue ayer»"
    campos_si_no: frozenset[str]      # datos que se preguntan por sí o no: un "Sí" es la respuesta, no confirma

    def desde_extraccion(self, extraido: dict, referencia: date) -> dict: ...

    def corregir(self, datos: dict, extraido: dict, referencia: date, *, texto: str = "",
                 campo: str | None = None) -> tuple[dict, list[dict]]:
        """Aplica una corrección (solo los campos no nulos). Devuelve los datos nuevos y los cambios. `texto` es lo que
        dijo la persona y `campo`, el dato que se le había preguntado, si se le preguntó uno."""
        ...

    def respuesta_directa(self, datos: dict, campo: str, texto: str, referencia: date) -> dict | None:
        """Si la persona contestó solo el dato que se le preguntó (un número, una fecha), lo toma sin el modelo."""
        ...

    def revisar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> Revision: ...

    def pregunta(self, datos: dict, revision: Revision) -> str: ...

    def confirmacion(self, datos: dict, revision: Revision) -> str: ...

    def ejecutar(self, conn: psycopg.Connection, datos: dict, hoy: date) -> UUID: ...

    def resumen(self, datos: dict) -> str: ...

    def anular(self, conn: psycopg.Connection, registro_id: UUID, motivo: str) -> None:
        """Anula la carga con la operación del panel: revierte stock y costos y queda registro (RF-13)."""
        ...
