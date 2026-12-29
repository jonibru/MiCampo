"""Cosecha y granos: cuánto rindió cada lote, dónde está el grano y qué se vendió (RF-14, RF-16, RF-30, RF-41, RN-05, RN-20,
RN-32, RN-33; pedido de Maxi del 28/12/2026).

"Hoy cosechamos 100 toneladas en el lote 3 y las embolsamos." Los kilos se cargan una sola vez, con la cosecha, y de ahí salen
el rinde, el stock y el margen. La base crea juntos la cosecha, sus kilos y la silobolsa nueva (app.cargar_cosecha).

- Una silobolsa puede tener grano de varios lotes. Lo que sale de ella se reparte según lo que había puesto cada uno: se
  recalcula cada vez recorriendo los movimientos por fecha, así una carga atrasada o una anulación quedan bien.
- Si sale más de lo que había, el faltante no se le carga a ningún lote: queda aparte y marcado para revisar (RN-32).
- El rinde es lo cosechado dividido las ha limpias del ciclo. Mover, vender o perder grano no lo cambia, tampoco si al vaciar
  la bolsa pesó distinto.
- Las silobolsas armadas sin cosecha (operaciones/silobolsas.py) suman al rinde del lote del que salió el grano, si se sabe:
  cada kilo se carga por un camino o por el otro, nunca por los dos. Si se carga la cosecha de una que ya estaba, se pregunta si
  es la misma: en ese caso se unen, sin sumar los kilos otra vez.
- El margen usa el precio de cada venta y, para lo que no se vendió o no tiene precio, el de referencia del grano. La condición
  2 no lleva flete. El alquiler se descuenta una sola vez, también si se pagó con grano.
- El grano guardado se cuenta por campaña: no se suma el de un año con el de otro, ni se mezclan en una silobolsa (pedido del
  28/12/2026). La campaña es la del ciclo del que salió; si no se sabe el lote, queda sin campaña.
- Los kilos los ven el dueño y el encargado. Los precios de venta, el comprador, la condición y el margen, solo quien ve todo
  (RB-18).
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, fecha_pasada, numero, numero_opcional, texto, ve_todo
from micampo.operaciones.gastos import nombre_campana
from micampo.operaciones.proyecciones import Calculadora, calculadora_del_ciclo
from micampo.operaciones.silobolsas import PARECEN_KILOS, con_rotulo, preparar_humedad
from micampo.operaciones.silobolsas import TONELADAS_MAXIMO as SILOBOLSA_MAXIMO_T

DESTINOS = ("bolson", "acopio", "directa")
SALIDAS = ("envio", "venta", "alquiler", "ajuste", "vaciado")
MONEDAS = ("USD", "ARS")
TONELADAS_MAXIMO = Decimal(20000)                # de una sola carga: con más, lo más probable es que hayan dicho kilos
PRECIO_MAXIMO = {"USD": Decimal(100000), "ARS": Decimal(1000000000)}
TIPO_CAMBIO_MAXIMO = Decimal(1000000)
KILOS_CAMION_MAXIMO = Decimal(200000)
MOTIVO_MAXIMO = 200
REPETIDA = "cosecha_repetida"
NOMBRE_ACOPIO_MAXIMO = 60
COMPRADOR_MAXIMO = 120
CASA = "Casa"
SILOBOLSA_MAXIMO_KG = SILOBOLSA_MAXIMO_T * 1000
_CENTAVO = Decimal("0.01")
_A_LA_ARGENTINA = str.maketrans(",.", ".,")
_SIN_SIEMBRA = "Ese lote no tiene la siembra cargada. Cargala primero y después cargá la cosecha."


# Preparar -------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Vendido:
    """Los datos de lo que se vendió. Sin precio: se completa después."""
    precio_t: Decimal | None = None              # por tonelada, en su moneda
    condicion: int = 1
    comprador: str | None = None
    moneda: str = "USD"
    tipo_cambio: Decimal | None = None           # de un precio en pesos; None: el del día


@dataclass(frozen=True)
class DatosCosecha:
    fecha: date
    ciclo_id: UUID
    kg: Decimal
    destino: str                                 # uno de DESTINOS
    silobolsa_id: UUID | None = None             # una que ya está
    nombre_nueva: str | None = None              # o una nueva, con su nombre
    lote_silobolsa_id: UUID | None = None        # dónde queda la nueva; None: en la casa
    acopio_id: UUID | None = None
    vendido: Vendido | None = None               # solo con destino 'directa'
    humedad_pct: Decimal | None = None
    vacia_id: UUID | None = None                 # la silobolsa vacía que se descuenta del stock
    unir: bool = False                           # son los kilos que la silobolsa ya tenía desde que se armó


@dataclass(frozen=True)
class Camion:
    """Los datos opcionales del camión de un envío o de una venta desde una silobolsa (RN-27)."""
    patente: str | None = None
    carta_porte: str | None = None
    kg_brutos: Decimal | None = None
    tara_kg: Decimal | None = None


@dataclass(frozen=True)
class DatosSalida:
    tipo: str                                    # uno de SALIDAS
    fecha: date
    kg: Decimal | None                           # None solo al vaciar: sale lo que quede
    silobolsa_id: UUID | None = None             # de dónde sale: una silobolsa o un acopio
    acopio_id: UUID | None = None
    cultivo_id: UUID | None = None               # hace falta si sale de un acopio
    acopio_destino_id: UUID | None = None        # de un envío
    vendido: Vendido | None = None               # de una venta
    campo_id: UUID | None = None                 # de un alquiler
    camiones: int | None = None
    camion: Camion = Camion()
    humedad_pct: Decimal | None = None           # de una venta
    motivo: str | None = None                    # de un ajuste


def preparar_kilos(toneladas) -> Decimal:
    t = numero(toneladas, "toneladas", "la cantidad")
    if t > TONELADAS_MAXIMO:
        raise ErrorValidacion("Son demasiadas toneladas para una sola carga. ¿No serán kilos?", "toneladas",
                              codigo=PARECEN_KILOS)
    kg = (t * 1000).quantize(_CENTAVO, ROUND_HALF_UP)
    if kg <= 0:
        raise ErrorValidacion("La cantidad tiene que ser más que cero.", "toneladas")
    return kg


def preparar_vendido(precio=None, condicion=None, comprador: str | None = None, moneda: str | None = None,
                     tipo_cambio=None) -> Vendido:
    moneda = moneda or "USD"
    if moneda not in MONEDAS:
        raise ErrorValidacion("Elegí la moneda del precio.", "moneda")
    precio_t = numero_opcional(precio, "precio", "el precio", maximo=PRECIO_MAXIMO[moneda])
    cambio = numero_opcional(tipo_cambio, "tipo_cambio", "el tipo de cambio", maximo=TIPO_CAMBIO_MAXIMO)
    if precio_t is None or moneda == "USD":
        moneda, cambio = "USD", None
    if cambio is not None:
        cambio = cambio.quantize(Decimal("0.0001"), ROUND_HALF_UP)
        if cambio <= 0:
            raise ErrorValidacion("El tipo de cambio tiene que ser más que cero.", "tipo_cambio")
    if precio_t is not None:
        precio_t = precio_t.quantize(Decimal("0.0001") if moneda == "USD" else _CENTAVO, ROUND_HALF_UP)
        if precio_t <= 0:
            raise ErrorValidacion("El precio tiene que ser más que cero.", "precio")
    if condicion is None:
        condicion = 1
    if isinstance(condicion, bool) or condicion not in (1, 2):
        raise ErrorValidacion("La condición es 1 o 2.", "condicion")
    comprador = texto_opcional(comprador, "comprador")
    if comprador is not None and len(comprador) > COMPRADOR_MAXIMO:
        raise ErrorValidacion(f"El comprador no puede tener más de {COMPRADOR_MAXIMO} letras.", "comprador")
    return Vendido(precio_t, condicion, comprador, moneda, cambio)


def preparar_cosecha(*, hoy: date, fecha: date | None, ciclo_id: UUID | None, toneladas, destino: str | None,
                     silobolsa_id: UUID | None = None, nombre_nueva: str | None = None,
                     lote_silobolsa_id: UUID | None = None, acopio_id: UUID | None = None, precio=None, condicion=None,
                     comprador: str | None = None, humedad=None, vacia_id: UUID | None = None, moneda: str | None = None,
                     tipo_cambio=None, unir: bool = False) -> DatosCosecha:
    """Revisa la forma de los datos, con los mensajes del contrato (docs/api-panel.md)."""
    fecha_pasada(fecha, hoy, "de la cosecha")
    if ciclo_id is None:
        raise ErrorValidacion("Elegí el lote.", "lote_id")
    kg = preparar_kilos(toneladas)
    if destino not in DESTINOS:
        raise ErrorValidacion("Decí a dónde fue el grano: silobolsa, acopio o vendido.", "destino")
    vendido = None
    if destino == "bolson" and kg > SILOBOLSA_MAXIMO_KG:
        raise ErrorValidacion("Son más de 500 toneladas para una sola silobolsa. ¿No serán kilos?", "toneladas",
                              codigo=PARECEN_KILOS)
    if destino == "bolson":
        if silobolsa_id is None:
            nombre_nueva = texto(nombre_nueva, "silobolsa", "la silobolsa")
            if len(nombre_nueva) > 60:
                raise ErrorValidacion("El nombre no puede tener más de 60 letras.", "silobolsa")
        else:
            nombre_nueva = vacia_id = lote_silobolsa_id = None
    else:
        silobolsa_id = nombre_nueva = lote_silobolsa_id = vacia_id = None
    if destino == "acopio":
        if acopio_id is None:
            raise ErrorValidacion("Elegí el acopio.", "acopio_id")
    else:
        acopio_id = None
    if destino == "directa":
        vendido = preparar_vendido(precio, condicion, comprador, moneda, tipo_cambio)
    return DatosCosecha(fecha, ciclo_id, kg, destino, silobolsa_id, nombre_nueva, lote_silobolsa_id, acopio_id, vendido,
                        preparar_humedad(humedad), vacia_id, unir and silobolsa_id is not None)


def preparar_camion(patente=None, carta_porte=None, kg_brutos=None, tara_kg=None) -> Camion:
    patente = texto_opcional(patente, "patente")
    if patente is not None and len(patente) > 20:
        raise ErrorValidacion("La patente no puede tener más de 20 letras.", "patente")
    carta_porte = texto_opcional(carta_porte, "carta_porte")
    if carta_porte is not None and len(carta_porte) > 40:
        raise ErrorValidacion("La carta de porte no puede tener más de 40 letras.", "carta_porte")
    brutos = numero_opcional(kg_brutos, "kg_brutos", "los kilos brutos", maximo=KILOS_CAMION_MAXIMO)
    tara = numero_opcional(tara_kg, "tara_kg", "la tara", maximo=KILOS_CAMION_MAXIMO, cero=True)
    if brutos is not None and tara is not None and tara >= brutos:
        raise ErrorValidacion("La tara tiene que ser menos que los kilos brutos.", "tara_kg")
    return Camion(patente, carta_porte, brutos, tara)


def preparar_salida(*, hoy: date, tipo: str | None, fecha: date | None, toneladas=None, silobolsa_id: UUID | None = None,
                    acopio_id: UUID | None = None, cultivo_id: UUID | None = None, acopio_destino_id: UUID | None = None,
                    precio=None, condicion=None, comprador: str | None = None, campo_id: UUID | None = None,
                    camiones: int | None = None, camion: Camion | None = None, humedad=None, moneda: str | None = None,
                    tipo_cambio=None, motivo: str | None = None) -> DatosSalida:
    if tipo not in SALIDAS:
        raise ErrorValidacion("Elegí qué se hizo con el grano.", "tipo")
    fecha_pasada(fecha, hoy, "del movimiento")
    if (silobolsa_id is None) == (acopio_id is None):
        raise ErrorValidacion("Decí de dónde sale el grano: una silobolsa o un acopio.", "desde")
    if tipo in ("envio", "vaciado") and silobolsa_id is None:
        raise ErrorValidacion("Elegí la silobolsa.", "desde")
    if silobolsa_id is None and cultivo_id is None:
        raise ErrorValidacion("Elegí el grano.", "cultivo_id")
    if tipo == "envio" and acopio_destino_id is None:
        raise ErrorValidacion("Elegí a qué acopio fue.", "acopio_destino_id")
    if tipo == "alquiler" and campo_id is None:
        raise ErrorValidacion("Elegí el campo que se paga.", "campo_id")
    if camiones is not None and (isinstance(camiones, bool) or not isinstance(camiones, int) or not 0 < camiones <= 1000):
        raise ErrorValidacion("Los camiones tienen que ser un número entero.", "camiones")
    con_camiones = silobolsa_id is not None and tipo in ("envio", "venta")
    motivo = texto_opcional(motivo, "motivo") if tipo == "ajuste" else None
    if motivo is not None and len(motivo) > MOTIVO_MAXIMO:
        raise ErrorValidacion(f"El motivo no puede tener más de {MOTIVO_MAXIMO} letras.", "motivo")
    return DatosSalida(tipo, fecha, None if tipo == "vaciado" else preparar_kilos(toneladas), silobolsa_id, acopio_id,
                       cultivo_id, acopio_destino_id if tipo == "envio" else None,
                       preparar_vendido(precio, condicion, comprador, moneda, tipo_cambio) if tipo == "venta" else None,
                       campo_id if tipo == "alquiler" else None, camiones if con_camiones else None,
                       camion if camion and con_camiones else Camion(), preparar_humedad(humedad) if tipo == "venta" else None,
                       motivo)


# Acopios y nombres ----------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Acopio:
    id: UUID
    nombre: str


def listar_acopios(conn: psycopg.Connection) -> list[Acopio]:
    return [Acopio(*f) for f in conn.execute(
        "select id, nombre from acopio where establecimiento_id = app.establecimiento_id() order by lower(nombre), id"
    ).fetchall()]


def acopio_por_nombre(conn: psycopg.Connection, nombre: str | None) -> UUID:
    """El acopio con ese nombre, sin mirar mayúsculas ni acentos. Si no está, se crea."""
    nombre = " ".join(texto(nombre, "acopio", "el nombre del acopio").split())
    if len(nombre) > NOMBRE_ACOPIO_MAXIMO:
        raise ErrorValidacion(f"El nombre no puede tener más de {NOMBRE_ACOPIO_MAXIMO} letras.", "acopio")
    conn.execute("insert into acopio (establecimiento_id, nombre) values (app.establecimiento_id(), %s) "
                 "on conflict (establecimiento_id, app.normalizar(nombre)) do nothing", (nombre,))
    return conn.execute("select id from acopio where establecimiento_id = app.establecimiento_id() "
                        "and app.normalizar(nombre) = app.normalizar(%s)", (nombre,)).fetchone()[0]


def lugar_del_nombre(campo: str | None) -> str:
    """«Campo Isleta» es Isleta; sin campo, la casa."""
    return re.sub(r"^\s*campo\s+(?=\S)", "", campo or "", flags=re.IGNORECASE).strip()[:50] or CASA


def nombre_para_cosecha(conn: psycopg.Connection, campo: str | None, ocupados: tuple[str, ...] = ()) -> str:
    """"Isleta-01", "Casa-02": el lugar y el número que sigue. Cuenta también las que ya se vaciaron, así un número no se
    repite. `ocupados`: las otras del mismo mensaje, que todavía no se cargaron."""
    lugar = lugar_del_nombre(campo)
    normal = conn.execute("select app.normalizar(%s)", (lugar,)).fetchone()[0]
    nombres = [f[0] for f in conn.execute(
        "select app.normalizar(n) from (select nombre from silobolsa where establecimiento_id = app.establecimiento_id() "
        "and anulada_en is null union all select unnest(%s::text[])) t (n)", (list(ocupados),)).fetchall()]
    usados = [int(m.group(1)) for n in nombres if (m := re.fullmatch(re.escape(normal) + r" ?- ?(\d{1,6})", n))]
    return f"{lugar}-{max(usados, default=0) + 1:02d}"


# Cargar y anular ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class CicloCosechado:
    id: UUID
    nombre: str                                  # "Girasol 2026/27"
    cultivo_id: UUID
    cultivo: str
    ha: Decimal
    lote_id: UUID
    campana_anio: int


def _en_t(kg: Decimal) -> str:
    return f"{f'{kg / 1000:,.3f}'.rstrip('0').rstrip('.').translate(_A_LA_ARGENTINA)} t"


def ciclo_para_cosechar(conn: psycopg.Connection, lote_id: UUID, fecha: date,
                        cultivo_id: UUID | None = None) -> CicloCosechado:
    """El ciclo sembrado del lote a esa fecha, también si ya se cerró. El día del cierre es del que se cierra, aunque ese mismo
    día se haya sembrado otro (RN-02). Con un grano dicho, el de ese grano."""
    filas = conn.execute(
        "select c.id, app.nombre_ciclo(c.id), c.cultivo_id, k.nombre, c.ha_limpias, c.lote_id, "
        "c.campana_anio from ciclo c join cultivo k on k.id = c.cultivo_id "
        "where c.establecimiento_id = app.establecimiento_id() and c.lote_id = %s and c.estado <> 'en_preparacion' "
        "and c.campana_anio is not null and c.fecha_inicio <= %s "
        "order by (c.fecha_cierre is not distinct from %s) desc, c.fecha_inicio desc, c.creado_en desc",
        (lote_id, fecha, fecha)).fetchall()
    ciclos = [CicloCosechado(*f) for f in filas]
    if not ciclos:
        raise ErrorValidacion(_SIN_SIEMBRA, "lote_id", codigo="ciclo_sin_siembra")
    if cultivo_id is None:
        return ciclos[0]
    del_grano = next((c for c in ciclos if c.cultivo_id == cultivo_id), None)
    if del_grano is None:
        raise ErrorValidacion(f"Ese lote está sembrado con {ciclos[0].cultivo.lower()}.", "cultivo_id",
                              codigo="cultivo_distinto")
    return del_grano


@dataclass(frozen=True)
class Parecida:
    """Algo ya cargado que puede ser la misma cosecha."""
    fecha: date
    kg: Decimal
    silobolsa: str | None
    acopio: str | None
    armada: bool                                 # la silobolsa se armó sin cosecha: se puede unir
    silobolsa_id: UUID | None


def cosecha_parecida(conn: psycopg.Connection, d: DatosCosecha) -> Parecida | None:
    """Si esos kilos ya están cargados: los de una silobolsa armada sin cosecha, que ya suman al rinde de su lote, u otra
    cosecha igual del mismo día. No frena la carga: quien carga dice si es la misma o es otra."""
    fila = conn.execute(
        "select m.fecha, m.kg, s.nombre, a.nombre, m.tipo = 'silobolsa', m.silobolsa_id "
        "from movimiento_grano m join ciclo c on c.id = %(ciclo)s "
        "left join silobolsa s on s.id = m.silobolsa_id left join acopio a on a.id = m.acopio_id "
        "left join cosecha co on co.id = m.cosecha_id "
        "where m.establecimiento_id = app.establecimiento_id() and m.anulada_en is null and m.kg = %(kg)s "
        "and m.cultivo_id = c.cultivo_id and case m.tipo "
        # La misma silobolsa con los mismos kilos, o la de otro nombre que salió de ese lote ese día.
        "when 'silobolsa' then %(destino)s = 'bolson' and m.fecha >= c.fecha_inicio and ("
        "m.silobolsa_id = %(silobolsa)s and (s.lote_origen_id is null or s.lote_origen_id = c.lote_id) "
        "or s.lote_origen_id = c.lote_id and m.fecha = %(fecha)s) "
        "when 'cosecha' then co.ciclo_id = c.id and m.fecha = %(fecha)s and co.destino = %(destino)s "
        "and (%(silobolsa)s::uuid is null or m.silobolsa_id = %(silobolsa)s) "
        "and m.acopio_id is not distinct from %(acopio)s::uuid else false end "
        "order by m.silobolsa_id is not distinct from %(silobolsa)s::uuid desc, m.tipo = 'silobolsa' desc, m.orden desc limit 1",
        {"ciclo": d.ciclo_id, "kg": d.kg, "destino": d.destino, "silobolsa": d.silobolsa_id, "fecha": d.fecha,
         "acopio": d.acopio_id}).fetchone()
    return Parecida(*fila) if fila else None


def cargar_cosecha(conn: psycopg.Connection, d: DatosCosecha) -> UUID:
    """Carga la cosecha con sus kilos y, si va a una nueva, la silobolsa. Devuelve el id de la cosecha."""
    v = d.vendido or Vendido(condicion=None)
    if d.silobolsa_id is not None and not d.unir:
        nombre, kg = conn.execute(
            "select max(s.nombre), coalesce(sum(m.kg), 0) from silobolsa s join movimiento_grano m on m.silobolsa_id = s.id "
            "and m.hacia = 'bolson' and m.anulada_en is null where s.establecimiento_id = app.establecimiento_id() and s.id = %s",
            (d.silobolsa_id,)).fetchone()
        if nombre is not None and kg + d.kg > SILOBOLSA_MAXIMO_KG:
            raise ErrorValidacion(f"Con esto, a la {con_rotulo(nombre)} le habrían entrado {_en_t(kg + d.kg)}. ¿No será otra?",
                                  "silobolsa", codigo="silobolsa_llena")
        _de_la_misma_campana(conn, d)
    with errores_de_la_base(duplicado="Ya hay una silobolsa con ese nombre.", no_existe="Algún dato elegido ya no existe.",
                            campo_duplicado="silobolsa"):
        return conn.execute(
            "select app.cargar_cosecha(%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (d.ciclo_id, d.fecha, d.kg, d.destino, d.silobolsa_id, d.nombre_nueva, d.lote_silobolsa_id, d.acopio_id,
             v.precio_t, v.condicion, v.comprador, d.humedad_pct, d.vacia_id, v.moneda, v.tipo_cambio, d.unir)).fetchone()[0]


def _de_la_misma_campana(conn: psycopg.Connection, d: DatosCosecha) -> None:
    """Una silobolsa con grano de una campaña no recibe el de otra."""
    fila = conn.execute("select c.campana_anio, c.cultivo_id from ciclo c where c.establecimiento_id = app.establecimiento_id() "
                        "and c.id = %s", (d.ciclo_id,)).fetchone()
    if fila is None:                             # la base dice que no existe
        return
    bolsa = next((b for b in listar_granos(conn, fila[1]).silobolsas if b.id == d.silobolsa_id), None)
    if bolsa is not None and bolsa.es_de_otra(fila[0]):
        raise ErrorValidacion(de_otra_campana(bolsa, fila[0]), "silobolsa", codigo="silobolsa_otra_campana")


def de_otra_campana(bolsa: "SilobolsaConGrano", anio: int) -> str:
    otra = next(c.anio for c in bolsa.campanas if c.anio not in (None, anio))
    return f"La {con_rotulo(bolsa.nombre)} tiene {nombre_campana(bolsa.cultivo.lower(), otra)}. Elegí otra o una nueva."


def cargar_salida(conn: psycopg.Connection, d: DatosSalida) -> UUID:
    """Un envío, una venta, un alquiler pagado con grano, un ajuste o una silobolsa que quedó vacía. Puede dejar el stock en
    negativo: se permite, se avisa y la base lo marca para revisar (RN-32)."""
    cultivo_id = d.cultivo_id
    if d.silobolsa_id is not None:
        fila = conn.execute("select cultivo_id from silobolsa where establecimiento_id = app.establecimiento_id() "
                            "and id = %s and anulada_en is null", (d.silobolsa_id,)).fetchone()
        if fila is None:
            raise NoExiste("La silobolsa no existe o ya está anulada.", "desde")
        cultivo_id = fila[0]
    kg = Decimal(0) if d.tipo == "vaciado" else d.kg       # lo que sobraba lo calcula la base
    v = d.vendido or Vendido(condicion=None)
    hacia = {"envio": "acopio", "venta": "vendido"}.get(d.tipo)
    with errores_de_la_base(no_existe="Algún dato elegido ya no existe."):
        return conn.execute(
            "insert into movimiento_grano (establecimiento_id, cultivo_id, fecha, kg, tipo, desde, hacia, acopio_id, "
            "silobolsa_id, precio_bruto_t_usd, precio_moneda, precio_dicho_t, precio_tipo_cambio, condicion, comprador, "
            "campo_id, camiones, patente_chasis, carta_porte, kg_brutos, tara_kg, humedad_pct, motivo) "
            "values (app.establecimiento_id(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
            "%s, %s) returning id",
            (cultivo_id, d.fecha, kg, d.tipo, "bolson" if d.silobolsa_id else "acopio", hacia,
             d.acopio_destino_id or d.acopio_id, d.silobolsa_id, *_precio(v), v.condicion, v.comprador, d.campo_id,
             d.camiones, d.camion.patente, d.camion.carta_porte, d.camion.kg_brutos, d.camion.tara_kg, d.humedad_pct,
             d.motivo)).fetchone()[0]


def _precio(v: Vendido) -> tuple:
    """precio_bruto_t_usd, precio_moneda, precio_dicho_t y precio_tipo_cambio. Lo dicho en pesos lo pasa a dólares la base."""
    return (None, "ARS", v.precio_t, v.tipo_cambio) if v.moneda == "ARS" else (v.precio_t, "USD", None, None)


def carta_de_porte_repetida(conn: psycopg.Connection, movimiento_id: UUID) -> bool:
    """RN-08: se avisa, no se rechaza."""
    return conn.execute(
        "select exists (select 1 from movimiento_grano o where o.establecimiento_id = m.establecimiento_id and o.id <> m.id "
        "and o.anulada_en is null and app.normalizar(o.carta_porte) = app.normalizar(m.carta_porte)) "
        "from movimiento_grano m where m.id = %s and m.carta_porte is not null", (movimiento_id,)).fetchone() == (True,)


def poner_precio(conn: psycopg.Connection, movimiento_id: UUID, precio, moneda: str | None = None, tipo_cambio=None) -> None:
    """El precio de algo vendido, si no se sabía o estaba mal. El encargado, solo en lo que cargó él y, si no ve los precios,
    solo si todavía no tiene (RB-18)."""
    v = preparar_vendido(precio, moneda=moneda, tipo_cambio=tipo_cambio)
    if v.precio_t is None:
        raise ErrorValidacion("Falta el precio.", "precio")
    with errores_de_la_base():
        fila = conn.execute(
            "update movimiento_grano set precio_bruto_t_usd = %s, precio_moneda = %s, precio_dicho_t = %s, "
            "precio_tipo_cambio = %s where id = %s and hacia = 'vendido' and anulada_en is null returning id",
            (*_precio(v), movimiento_id)).fetchone()
    if fila is None:
        raise NoExiste("La venta no existe o ya está anulada.")


def precio_actual(conn: psycopg.Connection, movimiento_id: UUID) -> Vendido:
    """El precio que tiene hoy una venta, sin mirar quién lo pregunta: es para no perderlo al corregir otra cosa. No se muestra
    a quien no ve todo (RB-18)."""
    usd, moneda, dicho, cambio = conn.execute(
        "select precio_bruto_t_usd, precio_moneda, precio_dicho_t, precio_tipo_cambio "
        "from movimiento_grano where id = %s", (movimiento_id,)).fetchone()
    return Vendido(dicho if moneda == "ARS" else usd, moneda=moneda, tipo_cambio=cambio)


def _anular(conn: psycopg.Connection, tabla: str, id_: UUID, motivo: str | None, que: str) -> None:
    with errores_de_la_base():
        fila = conn.execute(
            f"update {tabla} set anulada_en = now(), anulada_por = app.usuario_id(), motivo_anulacion = %s "  # noqa: S608
            "where id = %s and anulada_en is null returning id", (texto_opcional(motivo, "motivo"), id_)).fetchone()
    if fila is None:
        raise NoExiste(f"{que} no existe o ya está anulada.")


def anular_cosecha(conn: psycopg.Connection, cosecha_id: UUID, motivo: str | None = None) -> None:
    """Anula la cosecha y sus kilos; la silobolsa que se armó con ella, solo si no le queda nada (RN-09)."""
    _anular(conn, "cosecha", cosecha_id, motivo, "La cosecha")


@dataclass(frozen=True)
class LugarCorregido:
    id: UUID
    nombre: str
    es_silobolsa: bool                           # si no, es un acopio
    cultivo_id: UUID
    faltaba: Decimal                             # lo que ya había salido de más antes de corregir (RN-32)


def empezar_correccion(conn: psycopg.Connection, cosecha_id: UUID) -> LugarCorregido | None:
    """Antes de anular una cosecha para volver a cargarla corregida en la misma transacción (RF-13): la base no rechaza que la
    silobolsa quede un momento sin entradas. Devuelve a qué silobolsa o acopio habían ido los kilos, para mirar al final que
    alcancen."""
    conn.execute("select set_config('app.corrige_cosecha', %s, true)", (str(cosecha_id),))
    conn.execute("set constraints public.movimiento_grano_despues_de_anular deferred")   # marca al final, si sigue faltando (RN-32)
    fila = conn.execute("select coalesce(s.id, a.id), coalesce(s.nombre, a.nombre), s.id is not null, m.cultivo_id "
                        "from movimiento_grano m left join silobolsa s on s.id = m.silobolsa_id left join acopio a on a.id = m.acopio_id "
                        "where m.cosecha_id = %s and m.anulada_en is null and m.hacia in ('bolson', 'acopio')", (cosecha_id,)).fetchone()
    if fila is None:
        return None
    id_, nombre, es_silobolsa, cultivo_id = fila
    donde = {"silobolsa_id": id_} if es_silobolsa else {"acopio_id": id_, "cultivo_id": cultivo_id}
    return LugarCorregido(id_, nombre, es_silobolsa, cultivo_id, existencias(conn).faltante(**donde))


def ultima_silobolsa(conn: psycopg.Connection, ciclo_id: UUID) -> UUID | None:
    """A la que fue lo último que se cosechó de ese lote: «el resto, a la misma»."""
    fila = conn.execute(
        "select m.silobolsa_id from movimiento_grano m join cosecha c on c.id = m.cosecha_id "
        "where c.ciclo_id = %s and m.anulada_en is null and m.silobolsa_id is not null order by m.fecha desc, m.orden desc limit 1",
        (ciclo_id,)).fetchone()
    return fila and fila[0]


def anular_salida(conn: psycopg.Connection, movimiento_id: UUID, motivo: str | None = None) -> None:
    _anular(conn, "movimiento_grano", movimiento_id, motivo, "La carga")


# Dónde está el grano --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Movimiento:
    id: UUID
    cultivo_id: UUID
    fecha: date
    kg: Decimal
    tipo: str
    desde: str | None
    hacia: str | None
    acopio_id: UUID | None
    silobolsa_id: UUID | None
    precio_t: Decimal | None
    condicion: int | None
    comprador: str | None
    ciclo_id: UUID | None                        # de qué ciclo es lo que entra; None: no se sabe
    cosecha_id: UUID | None

    @property
    def de(self) -> tuple | None:
        return self._lugar(self.desde)

    @property
    def a(self) -> tuple | None:
        return self._lugar(self.hacia)

    def _lugar(self, donde: str | None) -> tuple | None:
        if donde == "bolson":
            return ("silobolsa", self.silobolsa_id, self.cultivo_id)
        return ("acopio", self.acopio_id, self.cultivo_id) if donde == "acopio" else None


@dataclass(frozen=True)
class Parte:
    """Lo vendido que le toca a un ciclo."""
    movimiento_id: UUID
    kg: Fraction
    precio_t: Decimal | None
    condicion: int


@dataclass
class DelCiclo:
    cosechado: Fraction = Fraction(0)
    vendido: list[Parte] = field(default_factory=list)
    alquiler: Fraction = Fraction(0)
    ajustado: Fraction = Fraction(0)             # consumo, pérdidas y lo que sobraba al vaciar
    guardado: Fraction = Fraction(0)             # en silobolsas y acopios, sin vender


@dataclass
class Existencias:
    """El resultado de recorrer los movimientos: cuánto hay en cada lugar, de qué ciclo es y qué pasó con lo de cada ciclo."""
    lugares: dict[tuple, dict[UUID | None, Fraction]]
    ciclos: dict[UUID | None, DelCiclo]
    movimientos: list[Movimiento]
    faltantes: dict[tuple, Fraction]             # lo que salió de cada lugar sin que hubiera entrado (RN-32)

    def _suma(self, partes_de, silobolsa_id, acopio_id, cultivo_id) -> Fraction:
        clave = ("silobolsa", silobolsa_id) if silobolsa_id else ("acopio", acopio_id)
        return sum((kg for (que, id_, cultivo), kg in partes_de.items()
                    if (que, id_) == clave and cultivo_id in (None, cultivo)), Fraction(0))

    def faltante(self, *, silobolsa_id: UUID | None = None, acopio_id: UUID | None = None,
                 cultivo_id: UUID | None = None) -> Decimal:
        return _kg(self._suma(self.faltantes, silobolsa_id, acopio_id, cultivo_id))

    def en(self, *, silobolsa_id: UUID | None = None, acopio_id: UUID | None = None,
           cultivo_id: UUID | None = None) -> Decimal:
        """Cuánto hay. Negativo si salió más de lo que entró."""
        hay = {lugar: sum(partes.values(), Fraction(0)) for lugar, partes in self.lugares.items()}
        return _kg(self._suma(hay, silobolsa_id, acopio_id, cultivo_id)
                   - self._suma(self.faltantes, silobolsa_id, acopio_id, cultivo_id))

    def mezcla(self, silobolsa_id: UUID) -> dict[UUID | None, Decimal]:
        return {c: _kg(kg) for (que, id_, _), partes in self.lugares.items() if (que, id_) == ("silobolsa", silobolsa_id)
                for c, kg in partes.items() if _kg(kg)}


def _kg(n: Fraction) -> Decimal:
    centavos = int(abs(n) * 100 + Fraction(1, 2))
    return Decimal(-centavos if n < 0 else centavos) / 100


_MOVIMIENTOS = """
  select m.id, m.cultivo_id, m.fecha, m.kg, m.tipo, m.desde, m.hacia, m.acopio_id, m.silobolsa_id, m.precio_bruto_t_usd,
         m.condicion, m.comprador, coalesce(co.ciclo_id, o.id), m.cosecha_id
    from movimiento_grano m
    left join cosecha co on co.id = m.cosecha_id
    left join silobolsa s on s.id = m.silobolsa_id and m.tipo = 'silobolsa'
    left join lateral (select c.id from ciclo c where c.establecimiento_id = m.establecimiento_id
                          and c.lote_id = s.lote_origen_id and c.cultivo_id = m.cultivo_id and c.estado <> 'en_preparacion'
                          and c.fecha_inicio <= m.fecha
                        order by (c.fecha_cierre is not distinct from m.fecha) desc, c.fecha_inicio desc limit 1) o on true
   where m.establecimiento_id = app.establecimiento_id() and m.anulada_en is null
   order by m.fecha, case when m.desde is null then 0 when m.desde = 'acopio' then 3 when m.tipo = 'vaciado' then 2 else 1 end,
            m.orden"""


def existencias(conn: psycopg.Connection) -> Existencias:
    return recorrer([Movimiento(*f) for f in conn.execute(_MOVIMIENTOS).fetchall()])


def salidas_de_silobolsa(conn: psycopg.Connection, silobolsa_id: UUID) -> list[Movimiento]:
    return [m for m in existencias(conn).movimientos if m.de == ("silobolsa", silobolsa_id, m.cultivo_id) and m.tipo != "vaciado"]


def recorrer(movimientos: list[Movimiento]) -> Existencias:
    """Los movimientos vienen por fecha. En un mismo día, primero lo que entra, después lo que sale de las silobolsas, con las que
    se vacían al final, y recién ahí lo que sale de los acopios: puede ser lo que llegó ese día."""
    lugares: dict[tuple, dict[UUID | None, Fraction]] = defaultdict(lambda: defaultdict(Fraction))
    ciclos: dict[UUID | None, DelCiclo] = defaultdict(DelCiclo)
    faltantes: dict[tuple, Fraction] = defaultdict(Fraction)
    for m in movimientos:
        kg = Fraction(m.kg)
        if m.de is None:
            partes = {m.ciclo_id: kg}
            ciclos[m.ciclo_id].cosechado += kg
        elif m.tipo == "vaciado":
            for ciclo, suyo in lugares.pop(m.de, {}).items():
                ciclos[ciclo].ajustado += suyo
            ciclos[None].ajustado -= faltantes.pop(m.de, Fraction(0))
            continue
        else:
            partes, falta = _sacar(lugares[m.de], kg)
            if falta:                            # no es de ningún lote: se desconoce de dónde salió
                faltantes[m.de] += falta
                partes[None] = partes.get(None, Fraction(0)) + falta
        for ciclo, suyo in partes.items():
            if m.a is not None:
                lugares[m.a][ciclo] += suyo
            elif m.hacia == "vendido":
                ciclos[ciclo].vendido.append(Parte(m.id, suyo, m.precio_t, m.condicion))
            elif m.tipo == "alquiler":
                ciclos[ciclo].alquiler += suyo
            else:
                ciclos[ciclo].ajustado += suyo
    for partes in lugares.values():
        for ciclo, kg in partes.items():
            ciclos[ciclo].guardado += kg
    ciclos[None].guardado -= sum(faltantes.values(), Fraction(0))
    return Existencias(lugares, ciclos, movimientos, faltantes)


def _sacar(hay: dict[UUID | None, Fraction], kg: Fraction) -> tuple[dict[UUID | None, Fraction], Fraction]:
    """Saca kilos en proporción a lo que hay de cada ciclo. Devuelve lo que le toca a cada uno y lo que faltó."""
    total = sum(hay.values(), Fraction(0))
    sale = min(kg, total)
    partes = {c: sale * k / total for c, k in hay.items() if k} if total else {}
    for c, suyo in partes.items():
        hay[c] -= suyo
    return partes, kg - sale


@dataclass(frozen=True)
class LoteEnBolsa:
    lote_id: UUID | None                         # None: no se sabe de qué lote es
    lote: str | None
    campo: str | None
    kg: Decimal


@dataclass(frozen=True)
class DeCampana:
    anio: int | None                             # None: no se sabe de qué lote salió
    kg: Decimal


@dataclass(frozen=True)
class SilobolsaConGrano:
    id: UUID
    nombre: str
    cultivo_id: UUID
    cultivo: str
    fecha: date
    lote: str | None                             # dónde está; None: en la casa
    campo: str | None
    kg: Decimal
    lotes: list[LoteEnBolsa]                     # de qué lotes es, el que más puso primero
    faltante: Decimal                            # lo que salió de más: hay que revisarlo (RN-32)
    campanas: list[DeCampana]                    # la más nueva primero

    def es_de_otra(self, anio: int) -> bool:
        return any(c.anio not in (None, anio) for c in self.campanas)


@dataclass(frozen=True)
class GranoEnAcopio:
    acopio_id: UUID
    acopio: str
    cultivo_id: UUID
    cultivo: str
    kg: Decimal
    faltante: Decimal
    campanas: list[DeCampana]


@dataclass(frozen=True)
class TotalGrano:
    """Lo guardado de un grano de una campaña."""
    cultivo_id: UUID
    cultivo: str
    anio: int | None
    en_silobolsas: Decimal
    en_acopios: Decimal
    silobolsas: int

    @property
    def kg(self) -> Decimal:
        return self.en_silobolsas + self.en_acopios


@dataclass(frozen=True)
class SinPrecio:
    """Algo vendido al que le falta el precio."""
    id: UUID
    fecha: date
    cultivo: str
    kg: Decimal
    de: str                                      # la silobolsa, el acopio o el lote
    comprador: str | None                        # y la condición, solo para quien ve todo (RB-18)
    condicion: int | None


@dataclass(frozen=True)
class Granos:
    silobolsas: list[SilobolsaConGrano]
    acopios: list[GranoEnAcopio]
    sin_precio: list[SinPrecio]

    @property
    def totales(self) -> list[TotalGrano]:
        """Por grano y campaña: del grano que más hay al que menos y, de cada uno, la campaña más nueva primero."""
        sumas: dict[tuple, list] = {}
        for lugar, donde in [(s, 0) for s in self.silobolsas] + [(a, 1) for a in self.acopios]:
            for c in lugar.campanas:
                suma = sumas.setdefault((lugar.cultivo_id, lugar.cultivo, c.anio), [Decimal(0), Decimal(0), 0])
                suma[donde] += c.kg
                suma[2] += donde == 0
        totales = [TotalGrano(*clave, *suma) for clave, suma in sumas.items()]
        del_grano: dict[UUID, Decimal] = defaultdict(Decimal)
        for t in totales:
            del_grano[t.cultivo_id] += t.kg
        return sorted(totales, key=lambda t: (-del_grano[t.cultivo_id], t.cultivo, -(t.anio or 0)))

    @property
    def varias_campanas(self) -> bool:
        """Si de algún grano hay de más de una campaña."""
        return len({t.cultivo_id for t in self.totales}) < len(self.totales)


def nombre_del_grano(cultivo: str, anio: int | None) -> str:
    """«Girasol 2026/27» o «Girasol sin campaña anotada»."""
    return nombre_campana(cultivo, anio) if anio else f"{cultivo} sin campaña anotada"


def _lotes_de_ciclos(conn: psycopg.Connection, ciclos) -> dict[UUID, tuple[UUID, str, str, int | None]]:
    return {f[0]: f[1:] for f in conn.execute(
        "select c.id, l.id, l.nombre, ca.nombre, c.campana_anio from ciclo c join lote l on l.id = c.lote_id "
        "join campo ca on ca.id = l.campo_id where c.id = any(%s)", ([c for c in ciclos if c],)).fetchall()}


def _campanas(e: Existencias, lotes: dict, lugar: tuple) -> list[DeCampana]:
    """Lo que hay en un lugar, por campaña. Lo que salió de más se descuenta de la única que pasó por ahí o, si hubo varias, queda
    sin campaña."""
    suma: dict[int | None, Fraction] = defaultdict(Fraction)
    for ciclo, kg in e.lugares.get(lugar, {}).items():
        suma[lotes[ciclo][3] if ciclo in lotes else None] += kg
    if falta := e.faltantes.get(lugar):
        suma[next(iter(suma)) if len(suma) == 1 else None] -= falta
    return [DeCampana(anio, _kg(kg)) for anio, kg in sorted(suma.items(), key=lambda x: -(x[0] or 0)) if _kg(kg)]


def listar_granos(conn: psycopg.Connection, cultivo_id: UUID | None = None) -> Granos:
    """Dónde está el grano hoy. Las silobolsas vacías y los acopios sin nada no van; lo que quedó en negativo, sí."""
    e = existencias(conn)
    lotes = _lotes_de_ciclos(conn, e.ciclos)
    bolsas = []
    for f in conn.execute(
            "select s.id, s.nombre, s.cultivo_id, k.nombre, s.fecha, l.nombre, ca.nombre from silobolsa s "
            "join cultivo k on k.id = s.cultivo_id left join lote l on l.id = s.lote_id left join campo ca on ca.id = l.campo_id "
            "where s.establecimiento_id = app.establecimiento_id() and s.anulada_en is null "
            "and (%s::uuid is null or s.cultivo_id = %s) order by k.nombre, s.fecha, s.creado_en, s.id",
            (cultivo_id, cultivo_id)).fetchall():
        kg, falta = e.en(silobolsa_id=f[0]), e.faltante(silobolsa_id=f[0])
        if kg or falta:
            suyos: dict[UUID | None, Decimal] = defaultdict(Decimal)
            for ciclo, k in e.mezcla(f[0]).items():
                suyos[ciclo if ciclo in lotes else None] += k
            de_lotes = [LoteEnBolsa(*(lotes[c][:3] if c else (None, None, None)), k) for c, k in suyos.items()]
            bolsas.append(SilobolsaConGrano(*f, kg, sorted(de_lotes, key=lambda x: (-x.kg, x.lote or "~")), falta,
                                            _campanas(e, lotes, ("silobolsa", f[0], f[2]))))
    acopios = [GranoEnAcopio(*f, kg, falta, _campanas(e, lotes, ("acopio", f[0], f[2]))) for f in conn.execute(
        "select a.id, a.nombre, k.id, k.nombre from acopio a cross join cultivo k "
        "where a.establecimiento_id = app.establecimiento_id() and (%s::uuid is null or k.id = %s) "
        "order by k.nombre, lower(a.nombre)", (cultivo_id, cultivo_id)).fetchall()
        for kg, falta in [(e.en(acopio_id=f[0], cultivo_id=f[2]), e.faltante(acopio_id=f[0], cultivo_id=f[2]))] if kg or falta]
    return Granos(bolsas, acopios, _sin_precio(conn, cultivo_id))


def _sin_precio(conn: psycopg.Connection, cultivo_id: UUID | None) -> list[SinPrecio]:
    return [SinPrecio(*f) for f in conn.execute(
        "select m.id, m.fecha, k.nombre, m.kg, coalesce(s.nombre, a.nombre, l.nombre, 'bolsón'), "
        "case when app.visibilidad() = 'todo' then m.comprador end, case when app.visibilidad() = 'todo' then m.condicion end "
        "from movimiento_grano m join cultivo k on k.id = m.cultivo_id left join silobolsa s on s.id = m.silobolsa_id "
        "left join acopio a on a.id = m.acopio_id left join cosecha co on co.id = m.cosecha_id "
        "left join ciclo c on c.id = co.ciclo_id left join lote l on l.id = c.lote_id "
        "where m.establecimiento_id = app.establecimiento_id() and m.anulada_en is null and m.hacia = 'vendido' "
        "and m.precio_bruto_t_usd is null and (%s::uuid is null or m.cultivo_id = %s) order by m.fecha, m.orden",
        (cultivo_id, cultivo_id)).fetchall()]


# Lo que se cargó ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class MovimientoCargado:
    """Una cosecha o una salida, para el historial y el detalle. El id es el del movimiento."""
    id: UUID
    tipo: str                                    # 'cosecha' o uno de SALIDAS
    fecha: date
    cultivo: str
    kg: Decimal
    lote_id: UUID | None                         # de una cosecha
    lote: str | None
    campo: str | None                            # el del lote o, en un alquiler, el que se paga
    silobolsa: str | None
    acopio: str | None                           # de dónde sale o a dónde va, según el tipo
    vendido: bool
    precio_t: Decimal | None                     # como la condición y el comprador, solo para quien ve todo (RB-18)
    condicion: int | None
    comprador: str | None
    humedad_pct: Decimal | None
    cosecha_id: UUID | None
    origen: str
    creado_por: UUID
    creado_por_nombre: str | None
    creado_en: object
    puede_anular: bool
    anulada: bool
    revisar: bool                                # salió más de lo que había (RN-32)
    motivo: str | None
    camiones: int | None
    patente: str | None
    carta_porte: str | None
    kg_brutos: Decimal | None
    tara_kg: Decimal | None
    precio_moneda: str
    precio_dicho_t: Decimal | None               # en pesos, si se dijo en pesos; solo para quien ve todo
    precio_tipo_cambio: Decimal | None


def inicio_ultima_cosecha(conn: psycopg.Connection, lote_id: UUID, hasta: date) -> date | None:
    """El primer día de la última cosecha del lote (si llevó varios días, es una sola), sin anuladas. None si no tiene."""
    fila = conn.execute(
        "select min(co.fecha) from cosecha co join ciclo c on c.id = co.ciclo_id "
        "where c.lote_id = %(lote)s and co.anulada_en is null and co.fecha <= %(hasta)s "
        "group by co.ciclo_id order by max(co.fecha) desc, min(co.fecha) desc limit 1",
        {"lote": lote_id, "hasta": hasta}).fetchone()
    return fila[0] if fila else None


def que_fue(m: MovimientoCargado) -> str:
    """La carga en una frase, sin la fecha, el lote ni el precio: «Cosecha de 60 t de girasol a la Silobolsa Casa-01»."""
    de = f"de {f'{m.kg / 1000:,.3f}'.rstrip('0').rstrip('.').translate(_A_LA_ARGENTINA)} t de {m.cultivo.lower()}"
    bolsa = f"la {con_rotulo(m.silobolsa)}" if m.silobolsa else None
    desde = bolsa or m.acopio
    comprador = f" a {m.comprador}" if m.comprador else ""
    if m.tipo == "cosecha":
        a = f"vendidas{comprador}" if m.vendido else f"a {desde}" if desde else ""
        return f"Cosecha {de}{', ' if m.vendido else ' '}{a}".rstrip()
    if m.tipo == "envio":
        return f"Envío {de} de {bolsa} a {m.acopio}"
    if m.tipo == "venta":
        return f"Venta {de} de {desde}{comprador}"
    if m.tipo == "alquiler":
        return f"Alquiler de {m.campo} con {de.removeprefix('de ')} de {desde}"
    if m.tipo == "ajuste":
        return f"Salida {de} de {desde}, sin venta" + (f": {m.motivo}" if m.motivo else "")
    return f"{con_rotulo(m.silobolsa)} vacía" + (f": salieron del stock {de.removeprefix('de ')}" if m.kg else "")


_CARGADO = """
  select m.id, m.tipo, m.fecha, k.nombre, m.kg, l.id, l.nombre, coalesce(ca.nombre, cp.nombre),
         s.nombre, a.nombre, m.hacia is not distinct from 'vendido',
         case when app.visibilidad() = 'todo' then m.precio_bruto_t_usd end, case when app.visibilidad() = 'todo' then m.condicion end,
         case when app.visibilidad() = 'todo' then m.comprador end,
         coalesce(co.humedad_pct, m.humedad_pct), m.cosecha_id, m.origen, m.creado_por,
         case when m.origen = 'administrador' then 'Administrador' else u.nombre end, m.creado_en,
         (app.es_dueno() or m.creado_por = app.usuario_id()), m.anulada_en is not null, m.revisar,
         m.motivo, m.camiones, m.patente_chasis, m.carta_porte, m.kg_brutos, m.tara_kg,
         case when app.visibilidad() = 'todo' then m.precio_moneda else 'USD' end,
         case when app.visibilidad() = 'todo' then m.precio_dicho_t end,
         case when app.visibilidad() = 'todo' then m.precio_tipo_cambio end
    from movimiento_grano m join cultivo k on k.id = m.cultivo_id
    left join cosecha co on co.id = m.cosecha_id left join ciclo c on c.id = co.ciclo_id left join lote l on l.id = c.lote_id
    left join campo ca on ca.id = l.campo_id left join campo cp on cp.id = m.campo_id
    left join silobolsa s on s.id = m.silobolsa_id left join acopio a on a.id = m.acopio_id
    left join usuario u on u.id = m.creado_por
   where m.establecimiento_id = app.establecimiento_id() and m.tipo <> 'silobolsa'"""


def listar_movimientos(conn: psycopg.Connection, *, lote_id: UUID | None = None, desde: date | None = None,
                       hasta: date | None = None) -> list[MovimientoCargado]:
    """Las cosechas y salidas vigentes, de la más nueva a la más vieja. Con lote_id, solo las cosechas de ese lote."""
    return [MovimientoCargado(*f) for f in conn.execute(
        f"{_CARGADO} and m.anulada_en is null and (%s::uuid is null or l.id = %s) and (%s::date is null or m.fecha >= %s) "
        "and (%s::date is null or m.fecha <= %s) order by m.fecha desc, m.orden desc",
        (lote_id, lote_id, desde, desde, hasta, hasta)).fetchall()]


def cosechas_del_ciclo(conn: psycopg.Connection, ciclo_id: UUID) -> list[MovimientoCargado]:
    """Las cosechas vigentes de un ciclo, de la primera a la última."""
    return [MovimientoCargado(*f) for f in conn.execute(
        f"{_CARGADO} and m.anulada_en is null and co.ciclo_id = %s order by m.fecha, m.orden", (ciclo_id,)).fetchall()]


def movimientos_por_id(conn: psycopg.Connection, ids: list[UUID]) -> list[MovimientoCargado]:
    """Los movimientos con esos ids, también los anulados, sin un orden. Para el historial (operaciones/historial.py)."""
    return [MovimientoCargado(*f) for f in conn.execute(f"{_CARGADO} and m.id = any(%s)", (ids,)).fetchall()]


def obtener_movimiento(conn: psycopg.Connection, movimiento_id: UUID) -> MovimientoCargado:
    """También si está anulado."""
    encontrado = movimientos_por_id(conn, [movimiento_id])
    if not encontrado:
        raise NoExiste("La carga no existe.")
    return encontrado[0]


def movimiento_de_cosecha(conn: psycopg.Connection, cosecha_id: UUID) -> UUID:
    return conn.execute("select id from movimiento_grano where cosecha_id = %s", (cosecha_id,)).fetchone()[0]


def anular_movimiento(conn: psycopg.Connection, movimiento_id: UUID, motivo: str | None = None) -> None:
    """Anula una cosecha o una salida."""
    m = obtener_movimiento(conn, movimiento_id)
    if m.cosecha_id is not None:
        anular_cosecha(conn, m.cosecha_id, motivo)
    else:
        anular_salida(conn, movimiento_id, motivo)


# Cómo le fue al lote --------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Margen:
    """En US$, de todo el lote. Con algo sin vender o sin precio es una estimación."""
    entra: Decimal
    flete: Decimal
    alquiler: Decimal
    gastos: Decimal
    cosecha: Decimal
    queda: Decimal
    estimado: bool


@dataclass(frozen=True)
class ResultadoLote:
    ciclo_id: UUID
    ciclo: str
    ha: Decimal
    kg: Decimal                                  # cosechados
    rinde: Decimal | None                        # kg por ha, enteros
    vendido: Decimal
    vendido_sin_precio: Decimal
    alquiler: Decimal                            # entregado al dueño del campo
    guardado: Decimal
    ajustado: Decimal                            # consumo, pérdidas y lo que sobró al vaciar una silobolsa
    precio_promedio_t: Decimal | None            # de lo vendido con precio; solo para quien ve todo
    precio_referencia_t: Decimal | None
    margen: Margen | None                        # solo para quien ve todo
    faltan: list[str]                            # lo que falta para dar el margen: 'precio', 'flete', 'cosecha', 'alquiler'…

    @property
    def margen_ha(self) -> Decimal | None:
        return None if self.margen is None or not self.ha else (self.margen.queda / self.ha).quantize(_CENTAVO, ROUND_HALF_UP)


def rindes(conn: psycopg.Connection, ciclos: list[UUID]) -> dict[UUID, tuple[Decimal, Decimal | None]]:
    """Los kilos cosechados y los kg por ha de cada ciclo que tiene alguno."""
    e = existencias(conn)
    return {i: (_kg(e.ciclos[i].cosechado), _rinde(e.ciclos[i].cosechado, ha)) for i, ha in conn.execute(
        "select id, ha_limpias from ciclo where establecimiento_id = app.establecimiento_id() and id = any(%s)",
        (ciclos,)).fetchall() if i in e.ciclos and e.ciclos[i].cosechado}


@dataclass(frozen=True)
class Cosechado:
    lote_id: UUID
    lote: str
    campo: str
    ciclo_id: UUID
    ciclo: str
    kg: Decimal
    rinde: Decimal | None


def ultimos_cosechados(conn: psycopg.Connection, lote_ids: list[UUID] | None = None,
                       cultivo_id: UUID | None = None) -> list[Cosechado]:
    """De cada lote, el último ciclo con algo cosechado."""
    e = existencias(conn)
    salida, vistos = [], set()
    for ciclo_id, nombre, ha, lote_id, lote, campo in conn.execute(
            "select c.id, app.nombre_ciclo(c.id), c.ha_limpias, l.id, l.nombre, ca.nombre from ciclo c "
            "join lote l on l.id = c.lote_id join campo ca on ca.id = l.campo_id "
            "where c.establecimiento_id = app.establecimiento_id() and c.id = any(%s) and (%s::uuid[] is null or l.id = any(%s)) "
            "and (%s::uuid is null or c.cultivo_id = %s) order by lower(ca.nombre), lower(l.nombre), c.fecha_inicio desc",
            ([i for i, c in e.ciclos.items() if i and c.cosechado], lote_ids, lote_ids, cultivo_id, cultivo_id)).fetchall():
        if lote_id not in vistos:
            vistos.add(lote_id)
            kg = e.ciclos[ciclo_id].cosechado
            salida.append(Cosechado(lote_id, lote, campo, ciclo_id, nombre, _kg(kg), _rinde(kg, ha)))
    return salida


def _rinde(kg: Fraction, ha: Decimal) -> Decimal | None:
    return _kg(kg / Fraction(ha)).quantize(Decimal(1), ROUND_HALF_UP) if ha else None


def resultado_ciclo(conn: psycopg.Connection, ciclo_id: UUID, e: Existencias | None = None, *,
                    con_margen: bool = True, precio_t: Decimal | None = None) -> ResultadoLote | None:
    """None si todavía no se cosechó nada. Con las existencias ya leídas, no las vuelve a leer. Sin `con_margen` van solo los
    kilos: es más rápido. Con `precio_t`, lo que no se vendió vale eso en lugar del precio de referencia."""
    fila = conn.execute("select app.nombre_ciclo(id), ha_limpias from ciclo where establecimiento_id = app.establecimiento_id() "
                        "and id = %s", (ciclo_id,)).fetchone()
    if fila is None:
        raise NoExiste("El ciclo no existe.")
    e = e or existencias(conn)
    if ciclo_id not in e.ciclos or not e.ciclos[ciclo_id].cosechado:
        return None
    nombre, ha = fila
    c = e.ciclos[ciclo_id]
    con_precio = [p for p in c.vendido if p.precio_t is not None]
    kg_con = sum((p.kg for p in con_precio), Fraction(0))
    promedio = margen = referencia = None
    faltan: list[str] = []
    if con_margen and ve_todo(conn):
        promedio = _kg(sum(p.kg * Fraction(p.precio_t) for p in con_precio) / kg_con) if kg_con else None
        calc = calculadora_del_ciclo(conn, ciclo_id)
        if precio_t is not None:
            calc = calc.con_precio(precio_t)
        referencia = calc.datos.precio_t
        margen, faltan = _margen(c, calc)
    vendido = sum((p.kg for p in c.vendido), Fraction(0))
    return ResultadoLote(ciclo_id, nombre, ha, _kg(c.cosechado), _rinde(c.cosechado, ha), _kg(vendido), _kg(vendido - kg_con),
                         _kg(c.alquiler), _kg(c.guardado), _kg(c.ajustado), promedio, referencia, margen, faltan)


def _margen(c: DelCiclo, calc: Calculadora) -> tuple[Margen | None, list[str]]:
    d, ha = calc.datos, Fraction(calc.ha)
    a_referencia = max(c.guardado, Fraction(0)) + c.alquiler + sum((p.kg for p in c.vendido if p.precio_t is None), Fraction(0))
    sin_flete = sum((p.kg for p in c.vendido if p.condicion == 2), Fraction(0))
    kilos = max(c.guardado, Fraction(0)) + c.alquiler + sum((p.kg for p in c.vendido), Fraction(0))
    faltan = [clave for clave, falta in (
        ("precio", d.precio_t is None and (a_referencia or d.modo == "alquilado_kg" and not calc.en_otro_grano)),
        ("flete", d.flete_t is None and kilos > sin_flete), ("cosecha", d.cosecha_ha is None), ("alquiler", d.modo is None),
        ("precio_alquiler", calc.en_otro_grano and calc.alquiler_usd_ha is None)) if falta]
    if faltan:
        return None, faltan
    precio, flete_t = Fraction(d.precio_t or 0), Fraction(d.flete_t or 0)
    entra = (a_referencia * precio + sum((p.kg * Fraction(p.precio_t) for p in c.vendido if p.precio_t is not None),
                                         Fraction(0))) / 1000
    flete = (kilos - sin_flete) * flete_t / 1000
    if d.modo == "alquilado_pct":
        alquiler = (entra - flete) * Fraction(d.alquiler) / 100
    elif calc.en_otro_grano:
        alquiler = Fraction(calc.alquiler_usd_ha) * ha
    elif d.modo == "alquilado_kg":                # los kilos fijos, a lo que quedan después del flete
        alquiler = Fraction(d.alquiler) * ha * (precio - flete_t) / 1000
    else:
        alquiler = Fraction(0)
    gastos, cosecha = Fraction(calc.gastado_ha) * ha, Fraction(d.cosecha_ha) * ha
    estimado = calc.cerrado is None or bool(a_referencia - c.alquiler) or calc.incompletas > 0
    return Margen(_kg(entra), _kg(flete), _kg(alquiler), _kg(gastos), _kg(cosecha),
                  _kg(entra - flete - alquiler - gastos - cosecha), estimado), []

