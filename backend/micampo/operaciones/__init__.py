"""Operaciones del sistema: las mismas para el bot y el panel, con las mismas validaciones.

Cada función recibe una conexión con la transacción y el contexto ya abiertos (micampo.db.transaccion) y no hace
commit: quien la llama decide qué entra en la misma transacción.
"""


class ErrorValidacion(Exception):
    """Un dato no cumple una regla fija. El mensaje se le puede mostrar a la persona tal cual."""
