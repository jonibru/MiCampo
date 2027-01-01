"""Qué va en cada tachada: las cuentas de la orden del plaguero (mejoras de diciembre, punto B).

Las ha de cada tachada son las que se dicen («2 de 55», pedido del 31/12/2026). Si no se dicen, una tachada es un tanque
lleno: rinde tanque ÷ caldo hectáreas; las llenas son las que entran enteras y la última lleva lo que queda. De cada
producto va dosis × ha de la tachada, y el agua es el caldo menos los productos líquidos (los que van en kilos no
descuentan). Lo que se dijo por tachada («30 kilos por tanque») va igual en todas. Se calcula con fracciones exactas y se redondea recién al final.

El panel hace la misma cuenta mientras se escribe (frontend/src/util/tachadas.ts): los dos se prueban con los mismos
casos (tests/unit/casos_tachadas.json).
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from micampo.operaciones import ErrorValidacion
from micampo.operaciones.comun import numero_legible

_CC = Decimal("0.001")                           # los productos, al cc o al gramo
_AGUA = Decimal("0.1")
_HA = Decimal("0.01")
_PARTE = Decimal("0.0001")                      # como las guarda la base: 110 ha en 3 iguales
MAX_TACHADAS = 200
MAX_MEDIDAS = 4                                  # las distintas entran como columnas en la hoja

Pedida = tuple[int | None, Decimal | None]       # cuántas y de cuántas ha; lo que no se dijo, None


@dataclass(frozen=True)
class Fila:
    """Cuánto va de algo. `partes`: en una tachada de cada medida, en el orden de Tachadas.grupos."""
    partes: tuple[Decimal, ...]
    total: Decimal
    llena: Decimal | None                        # None: esa clase de tachada no existe en esta orden
    ultima: Decimal | None


@dataclass(frozen=True)
class Tachadas:
    grupos: tuple[tuple[int, Decimal], ...]      # cuántas y de cuántas ha
    dichas: bool                                 # las ha de cada una se dijeron; si no, salen del tanque y el caldo
    llenas: int
    ha_llena: Decimal | None                     # None si no hay ninguna llena
    ha_ultima: Decimal | None                    # None si las llenas alcanzan justo
    productos: list[Fila]                        # en el orden en que se dieron
    agua: Fila | None                            # None: no se sabe cuánto lleva el tanque
    agua_ha: Decimal | None
    caldo_ha: Decimal | None

    @property
    def cantidad(self) -> int:
        return sum(n for n, _ in self.grupos)


def _redondo(valor: Fraction, paso: Decimal) -> Decimal:
    """A medio paso, para arriba, sin pasar por coma flotante."""
    pasos = valor / Fraction(paso)
    return Decimal(int(pasos + Fraction(1, 2))) * paso


def repartir(ha: Decimal, pedidas: list[Pedida]) -> list[Decimal]:
    """Las ha de cada tachada. Una de las partes puede venir a medias: «de 55» son las que entren y una con el resto; «2», dos
    iguales; ninguna de las dos cosas, una con lo que queda («2 de 50 y el resto»)."""
    fijas: list[Decimal] = []
    abiertas = [p for p in pedidas if p[0] is None or p[1] is None]
    for cuantas, cada in pedidas:
        if (cuantas is not None and not 0 < cuantas <= MAX_TACHADAS) or (cada is not None and cada <= 0):
            raise ErrorValidacion("Las tachadas y sus ha tienen que ser más que cero, y hasta "
                                  f"{MAX_TACHADAS} tachadas.", "tachadas")
        if cuantas is not None and cada is not None:
            fijas += [cada] * cuantas
    if not pedidas or len(abiertas) > 1:
        raise ErrorValidacion("No queda claro cuántas tachadas son y de cuántas ha.", "tachadas")
    resto = ha - sum(fijas)
    if abiertas and resto > 0:
        cuantas, cada = abiertas[0]
        if cada is None:
            fijas += [(resto / (cuantas or 1)).quantize(_PARTE, ROUND_HALF_UP)] * (cuantas or 1)
        else:
            enteras = int(resto / cada)
            if len(fijas) + enteras <= MAX_TACHADAS:
                fijas += [cada] * enteras + ([resto - enteras * cada] if resto > enteras * cada else [])
            else:
                raise ErrorValidacion(f"Una orden lleva hasta {MAX_TACHADAS} tachadas.", "tachadas")
    elif abiertas or abs(resto) > _HA * len(fijas):          # «3 de 36,67» para 110 ha vale
        raise ErrorValidacion(f"Las tachadas suman {numero_legible(sum(fijas))} ha y la orden es de {numero_legible(ha)}.",
                              "tachadas", codigo="tachadas_no_suman")
    if len(fijas) > MAX_TACHADAS:
        raise ErrorValidacion(f"Una orden lleva hasta {MAX_TACHADAS} tachadas.", "tachadas")
    if len(set(fijas)) > MAX_MEDIDAS:
        raise ErrorValidacion(f"Las tachadas pueden ser de hasta {MAX_MEDIDAS} medidas distintas.", "tachadas")
    return fijas


def calcular(ha: Decimal, tanque_l: Decimal | None, caldo_l_ha: Decimal | None, productos: list[tuple],
             tachadas: list[Decimal] | None = None) -> Tachadas:
    """productos: (unidad, dosis por ha), en litros ('l') o kilos ('kg'), o (unidad, None, cuánto va en cada tachada). Rechaza los
    que no entran en el caldo.
    tachadas: las ha de cada una, si se dijeron. Ahí el caldo puede faltar: es el tanque lleno en la más grande, y sin tanque
    no se dice cuánta agua va."""
    productos = [(p[0], *((Fraction(0), Fraction(p[2])) if len(p) > 2 and p[2] is not None else (Fraction(p[1]), Fraction(0))))
                 for p in productos]             # (unidad, por ha, por tachada)
    liquidos, fijos = (sum((p[n] for p in productos if p[0] == "l"), Fraction(0)) for n in (1, 2))
    if tachadas:
        mayor = max(tachadas)
        caldo = Fraction(caldo_l_ha) if caldo_l_ha else Fraction(tanque_l) / Fraction(mayor) if tanque_l else None
    else:
        caldo = Fraction(caldo_l_ha)
    if caldo is not None and liquidos > caldo:
        if tachadas and not caldo_l_ha:
            raise ErrorValidacion(f"Los productos suman {numero_legible(_redondo(liquidos, _CC), 3)} litros por ha: en una tachada de "
                                  f"{numero_legible(mayor)} ha no entran en el tanque de {numero_legible(tanque_l)} litros.",
                                  "tachadas", codigo="caldo_chico")
        raise ErrorValidacion(f"Los productos suman {numero_legible(_redondo(liquidos, _CC), 3)} litros por ha y el caldo es de "
                              f"{numero_legible(caldo_l_ha)}. Revisá las dosis o el caldo.", "caldo", codigo="caldo_chico")
    if tachadas:
        medidas = [(tachadas.count(m), Fraction(m)) for m in dict.fromkeys(tachadas)]
        llena, ultima = 0, 1 if len(medidas) > 1 else None
    else:
        por_tachada = Fraction(tanque_l) / caldo
        llenas = int(Fraction(ha) / por_tachada)
        resto = Fraction(ha) - llenas * por_tachada
        hay_ultima = _redondo(resto, _HA) > 0 or llenas == 0     # un resto que se lee como 0 ha no es otra tachada
        medidas = ([(llenas, por_tachada)] if llenas else []) + ([(1, resto)] if hay_ultima else [])
        llena, ultima = 0 if llenas else None, len(medidas) - 1 if hay_ultima else None
    grupos = tuple((n, _redondo(cada, _HA)) for n, cada in medidas)
    cuantas = sum(n for n, _ in medidas)
    for _, cada in medidas if caldo is not None and fijos else ():
        if liquidos * cada + fijos > caldo * cada:
            raise ErrorValidacion(f"En una tachada de {numero_legible(_redondo(cada, _HA))} ha los productos suman "
                                  f"{numero_legible(_redondo(liquidos * cada + fijos, _CC), 3)} litros y no entran: lleva "
                                  f"{numero_legible(_redondo(caldo * cada, _CC), 3)} litros en total.", "tachadas", codigo="caldo_chico")

    def fila(d: Fraction, fijo: Fraction, paso: Decimal) -> Fila:
        partes = tuple(_redondo(d * cada + fijo, paso) for _, cada in medidas)
        return Fila(partes, _redondo(d * Fraction(ha) + fijo * cuantas, paso), None if llena is None else partes[llena],
                    None if ultima is None else partes[ultima])

    agua = None if caldo is None else caldo - liquidos
    return Tachadas(grupos, bool(tachadas), 0 if llena is None else grupos[llena][0], None if llena is None else grupos[llena][1],
                    None if ultima is None else grupos[ultima][1], [fila(dosis, fijo, _CC) for _, dosis, fijo in productos],
                    None if agua is None else fila(agua, -fijos, _AGUA),
                    None if agua is None else _redondo(agua - fijos * cuantas / Fraction(ha), _AGUA),
                    None if caldo is None else _redondo(caldo, _HA))


def _cuantas(n: int, ha: Decimal) -> str:
    return f"{n} tachada{'' if n == 1 else 's'} de {numero_legible(ha)} ha"


def resumen(t: Tachadas) -> str:
    """"2 tachadas de 30 ha y 1 de 20 ha"."""
    primera, *otras = [_cuantas(*g) if not i else f"{g[0]} de {numero_legible(g[1])} ha" for i, g in enumerate(t.grupos)]
    return ", ".join([primera, *otras[:-1]]) + (f" y {otras[-1]}" if otras else "")


def titulos(t: Tachadas) -> list[str]:
    """Los títulos de las columnas del PDF: qué número de tachada es cada una."""
    salen, desde = [], 1
    for n, ha in t.grupos:
        hasta = desde + n - 1
        numeros = (f"Tachada {desde}" if n == 1 else f"Tachadas {desde} {'y' if n == 2 else 'a'} {hasta} (cada una)")
        salen.append(f"{numeros}: {numero_legible(ha)} ha" if t.dichas else numeros)
        desde = hasta + 1
    return salen


def partes(t: Tachadas) -> list[str]:
    """Los títulos del mensaje para el plaguero, uno por medida."""
    if len(t.grupos) == 1:
        return ["En la tachada" if t.cantidad == 1 else "En cada tachada"]
    if not t.dichas:
        return ["Tachada llena", "Última tachada"]
    return [f"Tachada de {numero_legible(ha)} ha" if n == 1 else f"En cada tachada de {numero_legible(ha)} ha" for n, ha in t.grupos]
