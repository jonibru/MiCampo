"""Operaciones del sistema: las mismas para el bot y el panel, con las mismas validaciones.

Cada función recibe una conexión con la transacción y el contexto ya abiertos (micampo.db.transaccion) y no hace
commit: quien la llama decide qué entra en la misma transacción.
"""
import unicodedata


class ErrorValidacion(Exception):
    """Un dato no cumple una regla fija. El mensaje se le puede mostrar a la persona tal cual.

    `campo` dice qué dato falló (por ejemplo "mm"), para que el panel lo marque; puede faltar.
    `codigo` es la marca fija de algunas reglas de la base (por ejemplo "equipo_no_propio" u "otro_ciclo_abierto"),
    para que el panel o el bot sepan qué preguntar; puede faltar.
    """

    def __init__(self, mensaje: str, campo: str | None = None, codigo: str | None = None):
        super().__init__(mensaje)
        self.campo = campo
        self.codigo = codigo


class NoExiste(ErrorValidacion):
    """El registro no existe, ya está anulado o es de otro establecimiento (no se distingue, RNF-16)."""


class SinPermiso(Exception):
    """El rol no puede hacer eso (por ejemplo, un encargado anula una carga ajena)."""


def texto_opcional(valor: str | None, campo: str | None = None) -> str | None:
    """Un texto opcional sin ningún carácter visible va nulo, como exige la base (blancos Unicode y de ancho cero
    no cuentan). Un texto con el carácter nulo no se puede guardar: se rechaza."""
    if valor is None:
        return None
    limpio = valor.strip()
    if all(c.isspace() or unicodedata.category(c) in ("Cf", "Zs", "Zl", "Zp", "Cc") for c in limpio):
        return None
    if "\x00" in limpio:
        raise ErrorValidacion("El texto tiene un carácter que no se puede guardar.", campo)
    return limpio
