"""Productos del establecimiento: del catálogo o propios (RF-03, RF-36, RN-30).

El catálogo, la búsqueda por nombre o alias y la copia de un producto del catálogo los resuelve la base
(app.buscar_productos, app.producto_desde_catalogo). Si no se sabe el precio, el producto queda pendiente para el
dueño (app.fijar_precio_pendiente), que además completa las labores que se cargaron sin ese precio (RN-10).
Precios solo para quien puede ver costos (RB-18, RB-26).

Cada categoría tiene sus unidades (pedido del 26/12/2026): semillas en bolsas, repuestos y silobolsas por unidad, «otro»
en litros, kilos, unidades o metros, y el resto en litros o kilos. Lo que va por unidad o por metro se compra y suma
stock, pero no es insumo de una labor (RN-36): por eso la búsqueda pregunta para qué es (`para`).

En repuestos, silobolsas y otros el nombre es el que escribe la persona: si vuelve a comprar lo mismo, se suma a la misma
fila (app.clave_nombre: sin mayúsculas, tildes ni plural).
"""
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

import psycopg

from micampo.operaciones import ErrorValidacion, NoExiste, SinPermiso, texto_opcional
from micampo.operaciones.comun import errores_de_la_base, numero, numero_opcional, texto, ve_costos

CATEGORIAS = ("herbicida", "insecticida", "fungicida", "coadyuvante", "fertilizante", "semilla", "silobolsa", "repuesto",
              "otro")
POR_UNIDAD = {"repuesto": "Los repuestos", "silobolsa": "Las silobolsas"}    # siempre por unidad
SE_SUMAN = ("silobolsa", "repuesto", "otro")   # el nombre lo pone la persona: lo repetido es la misma fila
SOLO_STOCK = ("unidad", "m")                    # se compran y se usan, pero no son insumo de una labor (RN-36)
# Para qué se busca: un insumo de labor (nada de SOLO_STOCK), lo que hay en stock (los repuestos tienen su propia lista)
# o lo que se compró (todo).
_SIRVE = {"labor": lambda categoria, unidad: unidad not in SOLO_STOCK,
          "stock": lambda categoria, unidad: categoria != "repuesto",
          "compra": lambda categoria, unidad: True}
UNIDADES = ("l", "kg", "bolsa", "unidad", "m")
POR = {"l": "litro", "kg": "kilo", "bolsa": "bolsa", "unidad": "unidad", "m": "metro"}
FORMULACIONES = ("liquido", "solido")
TIPOS_REPUESTO = ("cubierta", "filtro", "correa", "otro")
FACTOR_RARO = Decimal(5)                         # RB-29: más de 5 veces arriba o abajo
RESULTADOS = 8
PRECIO_MAXIMO = Decimal("9999999999")         # numeric(14,4)
LETRAS_MINIMAS = 2


@dataclass(frozen=True)
class Encontrado:
    """Un resultado de la búsqueda: un producto propio (producto_id) o uno del catálogo (catalogo_id)."""
    producto_id: UUID | None
    catalogo_id: UUID | None
    origen: str                                  # 'propio' o 'catalogo'
    nombre: str
    categoria: str
    unidad: str
    cultivo_id: UUID | None                      # semillas
    cultivo: str | None
    kg_por_bolsa: Decimal | None
    semillas_por_bolsa: int | None
    precio_pendiente: bool
    precio_usd: Decimal | None                   # None si el rol no ve costos (o si está pendiente)
    ve_costos: bool
    similitud: float = 0.0                       # con lo buscado: 1 es el nombre o un alias exacto (el bot, RB-26)
    modelo: str | None = None                    # repuestos: distingue dos con el mismo nombre
    rodado: str | None = None                    # cubiertas
    tipo_repuesto: str | None = None


_DATOS_SEMILLA = """
    select x.cultivo_id, cu.nombre, x.kg_por_bolsa, x.semillas_por_bolsa, {precio} is null,
           case when x.categoria = 'repuesto' then x.modelo end, x.rodado, x.tipo_repuesto
    from {tabla} x left join cultivo cu on cu.id = x.cultivo_id where x.id = %s"""


def _completar(conn, producto_id, catalogo_id, origen, nombre, categoria, unidad, precio, costos,
               similitud: float = 0.0) -> Encontrado:
    """Suma lo que app.buscar_productos no devuelve: los datos de la semilla y del repuesto, y si el precio está
    pendiente."""
    if producto_id is not None:
        consulta, clave = _DATOS_SEMILLA.format(precio="x.precio_promedio_usd", tabla="producto"), producto_id
    else:
        consulta, clave = _DATOS_SEMILLA.format(precio="x.precio_referencia_usd", tabla="catalogo_producto"), catalogo_id
    cultivo_id, cultivo, kg, semillas, pendiente, modelo, rodado, tipo = conn.execute(consulta, (clave,)).fetchone()
    return Encontrado(producto_id, catalogo_id, origen, nombre, categoria, unidad, cultivo_id, cultivo, kg, semillas,
                      pendiente, precio if costos else None, costos, similitud, modelo, rodado, tipo)


def buscar_productos(conn: psycopg.Connection, texto_buscado: str | None, categoria: str | None = None,
                     para: str = "labor") -> list[Encontrado]:
    """Busca por nombre o alias entre los productos propios y el catálogo. Sin categoría, trae los que sirven `para`
    eso (_SIRVE): para una labor, nada que vaya por unidad (RN-36). Con menos de 2 letras no busca."""
    if categoria is not None and categoria not in CATEGORIAS:
        raise ErrorValidacion("Esa categoría no existe.", "categoria")
    buscado = texto_opcional(texto_buscado if isinstance(texto_buscado, str) else None)
    if buscado is None or len(buscado) < LETRAS_MINIMAS:
        return []
    costos = ve_costos(conn)
    filas = conn.execute(
        "select producto_id, catalogo_id, origen, nombre_visible, categoria, unidad, precio_usd, similitud "
        "from app.buscar_productos(%s, %s, %s)", (buscado, categoria, 50)).fetchall()
    filas = [f for f in filas if categoria is not None or _SIRVE[para](f[4], f[5])][:RESULTADOS]
    return [_completar(conn, *f[:7], costos, f[7]) for f in filas]


# Con menos consonantes, palabras de cosas distintas coinciden (glifo y glufo): no se comparan.
CONSONANTES_MINIMAS = 4


def _consonantes(palabra: str) -> str:
    """«Roundup», «randap» y «raundap» son «rndp»: sin acentos ni vocales, y sin repetir la misma letra seguida."""
    plana = "".join(c for c in unicodedata.normalize("NFD", palabra.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiou]", "", plana))


def _suena(palabra: str) -> tuple[bool, str]:
    """Las consonantes y si empieza con vocal: «maestro» no es «Amistar», aunque tengan las mismas."""
    plana = unicodedata.normalize("NFD", palabra.lower())
    return plana[:1] in tuple("aeiou"), _consonantes(palabra)


def palabras_para_comparar(nombre: str) -> list[str]:
    """Las palabras de un nombre que se comparan por sus consonantes: solo letras, y con las mínimas."""
    return [p for p in re.findall(r"[^\W_]+", nombre) if p.isalpha() and len(_consonantes(p)) >= CONSONANTES_MINIMAS]


def mismas_consonantes(dicho: str, nombre: str) -> str | None:
    """La parte de `nombre` (un nombre o un alias) que tiene las mismas consonantes que lo dicho, o None: «randap» en
    «Roundup Control Max» es «Roundup». Tienen que estar todas las palabras dichas, o todo lo dicho junto («round
    up»), y la que nombra la marca."""
    disponibles = palabras_para_comparar(nombre)
    if not disponibles:
        return None
    # La primera es la que nombra la marca: «central» no es «Roundup Control Max».
    principal = disponibles[0]
    junto = "".join(p for p in re.findall(r"[^\W_]+", dicho) if p.isalpha())
    if _suena(junto) == _suena(principal):
        return principal
    dichas = {_suena(p) for p in palabras_para_comparar(dicho)}
    iguales = [p for p in disponibles if _suena(p) in dichas]
    return " ".join(iguales) if principal in iguales and {_suena(p) for p in iguales} == dichas else None


def buscar_por_consonantes(conn: psycopg.Connection, dicho: str, para: str = "labor") -> list[tuple[Encontrado, str]]:
    """Para un nombre mal transcripto que buscar_productos no encontró (RB-28): los productos propios y del catálogo con
    un nombre o alias de las mismas consonantes, cada uno con la parte que coincidió. Son para preguntar, nunca para
    elegir solos. No se baja el parecido mínimo de la búsqueda: «randap» y «roundup» dan 0,07."""
    filas = conn.execute(
        "select nombre, alias, categoria, unidad from producto "
        "where establecimiento_id = app.establecimiento_id() and activo union all "
        "select nombre, alias, categoria, unidad from catalogo_producto where activo").fetchall()
    coinciden = {}
    for nombre, alias, categoria, unidad in filas:
        if not _SIRVE[para](categoria, unidad):
            continue
        for t in (nombre, *(alias or [])):
            parte = mismas_consonantes(dicho, t)
            if parte:
                coinciden.setdefault(t, parte)
    encontrados = {}
    for t, parte in sorted(coinciden.items()):
        # La búsqueda de siempre, con el nombre bien escrito: sin duplicar propio y catálogo, y con el precio según rol.
        for e in buscar_productos(conn, t, para=para):
            if e.similitud >= 1:
                encontrados.setdefault(e.producto_id or e.catalogo_id, (e, parte))
    return list(encontrados.values())[:RESULTADOS]


def listar_productos(conn: psycopg.Connection) -> list[tuple[Encontrado, Decimal]]:
    """Los productos del establecimiento con su stock y su precio de referencia (sin precio para quien no ve costos,
    RB-18), por categoría y nombre: la pantalla donde se cambia el precio (RN-30, decisión del 13/12/2026)."""
    costos = ve_costos(conn)
    filas = conn.execute(
        "select p.id, p.catalogo_id, 'propio', app.nombre_visible(p.nombre, p.concentracion_pct), p.categoria, "
        "       p.unidad, p.precio_promedio_usd, coalesce(s.stock, 0) "
        "from producto p left join stock_producto s on s.producto_id = p.id "
        "where p.establecimiento_id = app.establecimiento_id() "
        "order by p.categoria, lower(app.nombre_visible(p.nombre, p.concentracion_pct))").fetchall()
    return [(_completar(conn, *f[:7], costos), f[7]) for f in filas]


@dataclass(frozen=True)
class StockNegativo:
    producto_id: UUID
    nombre: str
    unidad: str
    stock: Decimal


def pasaron_a_negativo(conn: psycopg.Connection, labores: list[UUID]) -> list[StockNegativo]:
    """Los productos de esas labores, cargadas en esta misma transacción, que quedaron con stock negativo y antes tenían 0
    o más (D6). Antes es sin nada de lo que hizo la transacción: now() es su hora, la de todo lo que cargó o anuló."""
    return [StockNegativo(*f) for f in conn.execute(
        "select p.id, app.nombre_visible(p.nombre, p.concentracion_pct), p.unidad, s.despues from ("
        "  select m.producto_id, coalesce(sum(m.cantidad) filter (where m.anulada_en is null), 0) as despues, "
        "         coalesce(sum(m.cantidad) filter (where m.creado_en <> now() "
        "                  and (m.anulada_en is null or m.anulada_en = now())), 0) as antes "
        "  from movimiento_stock m where m.establecimiento_id = app.establecimiento_id() "
        "  and m.producto_id in (select i.producto_id from labor_insumo i where i.labor_id = any(%s)) "
        "  group by m.producto_id) s "
        "join producto p on p.id = s.producto_id where s.despues < 0 and s.antes >= 0 order by 2", (labores,)).fetchall()]


def productos_para_elegir(conn: psycopg.Connection, para: str = "labor") -> list[Encontrado]:
    """Lo que se puede elegir sin escribir el nombre (pedido del 20/12/2026): los del establecimiento y los del
    catálogo que todavía no tiene, por categoría y nombre. Para una labor, nada que vaya por unidad (RN-36); para una
    compra, todo."""
    costos = ve_costos(conn)
    filas = conn.execute(
        "select p.id, p.catalogo_id, 'propio', app.nombre_visible(p.nombre, p.concentracion_pct) as visible, "
        "       p.categoria, p.unidad, p.precio_promedio_usd "
        "from producto p where p.establecimiento_id = app.establecimiento_id() and p.activo "
        "union all "
        "select null, c.id, 'catalogo', app.nombre_visible(c.nombre, c.concentracion_pct), c.categoria, c.unidad, "
        "       c.precio_referencia_usd "
        "from catalogo_producto c where c.activo and not exists ("
        "  select 1 from producto p where p.establecimiento_id = app.establecimiento_id() and p.catalogo_id = c.id) "
        "order by 5, 4").fetchall()
    return [_completar(conn, *f, costos) for f in filas if _SIRVE[para](f[4], f[5])]


@dataclass(frozen=True)
class Repuesto:
    """Un repuesto con su stock: tipo, modelo y, en las cubiertas, el rodado (HU-12)."""
    producto_id: UUID
    nombre: str
    tipo_repuesto: str
    modelo: str
    rodado: str | None
    stock: Decimal


def listar_repuestos(conn: psycopg.Connection) -> list[Repuesto]:
    """Los repuestos del establecimiento con su stock (la misma vista que usa listar_productos), por tipo y modelo.
    El filtro por máquina o modelo lo hace quien llama: el texto del modelo es libre (RF-19)."""
    filas = conn.execute(
        "select p.id, p.nombre, p.tipo_repuesto, p.modelo, p.rodado, coalesce(s.stock, 0) "
        "from producto p left join stock_producto s on s.producto_id = p.id "
        "where p.establecimiento_id = app.establecimiento_id() and p.categoria = 'repuesto' "
        "order by p.tipo_repuesto, lower(p.modelo), lower(p.nombre)").fetchall()
    return [Repuesto(*f) for f in filas]


def obtener_producto(conn: psycopg.Connection, producto_id: UUID) -> Encontrado:
    """Un producto del establecimiento en el formato de la búsqueda."""
    fila = conn.execute(
        "select id, catalogo_id, 'propio', app.nombre_visible(nombre, concentracion_pct), categoria, unidad, "
        "precio_promedio_usd from producto where id = %s and establecimiento_id = app.establecimiento_id()",
        (producto_id,)).fetchone()
    if fila is None:
        raise NoExiste("El producto no existe.")
    return _completar(conn, *fila, ve_costos(conn))


def agregar_desde_catalogo(conn: psycopg.Connection, catalogo_id: UUID, kg_por_bolsa=None) -> UUID:
    """Copia un producto del catálogo al establecimiento con su precio de referencia como precio inicial (RN-30).
    Si ya estaba (copiado antes, o uno propio igual), devuelve ese: no se duplica."""
    kg = numero_opcional(kg_por_bolsa, "kg_por_bolsa", "el peso por bolsa", maximo=Decimal("999999"))
    with errores_de_la_base(no_existe="El producto no está en el catálogo."):
        return conn.execute("select app.producto_desde_catalogo(%s, %s)", (catalogo_id, kg)).fetchone()[0]


def crear_producto(conn: psycopg.Connection, *, nombre: str, categoria: str, unidad: str, precio_usd=None,
                   cultivo_id: UUID | None = None, variedad: str | None = None, kg_por_bolsa=None,
                   semillas_por_bolsa=None, principio_activo: str | None = None, concentracion_pct=None,
                   formulacion: str | None = None, tipo_repuesto: str | None = None, modelo: str | None = None,
                   rodado: str | None = None, notas: str | None = None, sumar_si_existe: bool = False) -> UUID:
    """Un producto propio, que no está en el catálogo (RF-03, RN-30). Sin precio queda pendiente para el dueño.

    Las reglas de cada categoría (semillas en bolsas, con peso y cultivo, RN-13; repuestos por unidad, con tipo y
    modelo, RF-19; silobolsas por unidad) las controla la base; acá se avisan antes, con un mensaje claro.

    `sumar_si_existe` (al comprar): un repuesto, una silobolsa u otro que ya está devuelve ese producto en vez de
    rechazarse, para que la compra se sume a su fila."""
    nombre = texto(nombre, "nombre", "el nombre")
    if not categoria:
        raise ErrorValidacion("Falta la categoría.", "categoria")
    if not unidad:
        raise ErrorValidacion("Falta la unidad.", "unidad")
    if categoria not in CATEGORIAS:
        raise ErrorValidacion("Esa categoría no existe.", "categoria")
    if unidad not in UNIDADES:
        raise ErrorValidacion("La unidad tiene que ser litros, kilos, bolsas, unidades o metros.", "unidad")
    precio = numero_opcional(precio_usd, "precio_usd", "el precio", cero=True, maximo=PRECIO_MAXIMO)
    if precio is not None and not ve_costos(conn):   # RN-30, RB-18: sin precio, queda pendiente para el dueño
        raise SinPermiso("Solo quien ve los costos puede poner el precio de un producto.")
    kg = numero_opcional(kg_por_bolsa, "kg_por_bolsa", "el peso por bolsa", maximo=Decimal("999999"))
    semillas = numero_opcional(semillas_por_bolsa, "semillas_por_bolsa", "las semillas por bolsa", maximo=Decimal("2000000000"))
    if semillas is not None and semillas != semillas.to_integral_value():
        raise ErrorValidacion("Las semillas por bolsa van sin decimales.", "semillas_por_bolsa")
    concentracion = numero_opcional(concentracion_pct, "concentracion_pct", "la concentración",
                                    maximo=Decimal(100))
    if formulacion is not None and formulacion not in FORMULACIONES:
        raise ErrorValidacion("La formulación tiene que ser líquida o sólida.", "formulacion")
    if categoria == "semilla":
        if unidad != "bolsa":
            raise ErrorValidacion("La semilla va en bolsas.", "unidad")
        if cultivo_id is None:
            raise ErrorValidacion("Falta el cultivo de la semilla.", "cultivo_id")
        if kg is None:
            raise ErrorValidacion("Falta el peso por bolsa.", "kg_por_bolsa")
    elif unidad == "bolsa" and categoria != "semilla":
        raise ErrorValidacion("Solo las semillas se cuentan en bolsas.", "unidad")
    if categoria in POR_UNIDAD and unidad != "unidad":
        raise ErrorValidacion(f"{POR_UNIDAD[categoria]} se cuentan por unidad.", "unidad")
    if unidad == "unidad" and categoria not in (*POR_UNIDAD, "otro"):
        raise ErrorValidacion("Por unidad se cuentan solo los repuestos, las silobolsas y los otros.", "unidad")
    if unidad == "m" and categoria != "otro":
        raise ErrorValidacion("En metros se cuentan solo los otros.", "unidad")
    if categoria == "repuesto":
        if tipo_repuesto not in TIPOS_REPUESTO:
            raise ErrorValidacion("Falta el tipo de repuesto.", "tipo_repuesto")
        texto(modelo, "modelo", "el modelo")
        if (tipo_repuesto == "cubierta") != (texto_opcional(rodado) is not None):
            raise ErrorValidacion("El rodado va solo en las cubiertas, y en todas.", "rodado")
    else:
        modelo = rodado = None
    if categoria in SE_SUMAN:
        iguales = los_mismos(conn, categoria, nombre, modelo, rodado, concentracion, formulacion)
        if iguales:
            de_esa_unidad = [i for i in iguales if i[2] == unidad]
            if sumar_si_existe and len(de_esa_unidad) > 1:       # nunca se elige solo a cuál sumar
                raise ErrorValidacion(f"Tenés más de un producto que puede ser «{nombre}»: elegí cuál de la lista.",
                                      "nombre")
            if sumar_si_existe and de_esa_unidad:
                return de_esa_unidad[0][0]
            _, como_esta, su_unidad = iguales[0]
            if categoria == "repuesto":
                raise ErrorValidacion(f"Ya está «{como_esta}» como repuesto para ese modelo.", "modelo")
            _repetido(su_unidad, unidad)
    if categoria != "repuesto":                     # el nombre no se repite sin distinguir tildes ni espacios
        igual = conn.execute(
            "select unidad from producto where establecimiento_id = app.establecimiento_id() "
            "and categoria <> 'repuesto' and app.normalizar(nombre) = app.normalizar(%s) "
            "and concentracion_pct is not distinct from %s and formulacion is not distinct from %s",
            (nombre, concentracion, formulacion)).fetchone()
        if igual:
            _repetido(igual[0], unidad)
    with errores_de_la_base(duplicado="Ya hay un producto con ese nombre.", no_existe="El cultivo no existe."):
        return conn.execute(
            "insert into producto (establecimiento_id, nombre, categoria, unidad, precio_inicial_usd, cultivo_id, "
            "variedad, kg_por_bolsa, semillas_por_bolsa, principio_activo, concentracion_pct, formulacion, "
            "tipo_repuesto, modelo, rodado, notas) values "
            "(app.establecimiento_id(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id",
            (nombre, categoria, unidad, precio, cultivo_id if categoria == "semilla" else None,
             texto_opcional(variedad, "variedad"), kg, semillas, texto_opcional(principio_activo, "principio_activo"),
             concentracion, formulacion, tipo_repuesto if categoria == "repuesto" else None,
             texto_opcional(modelo, "modelo"), texto_opcional(rodado, "rodado"),
             texto_opcional(notas, "notas") if categoria == "repuesto" else None),
        ).fetchone()[0]


def los_mismos(conn, categoria, nombre, modelo=None, rodado=None, concentracion=None, formulacion=None
               ) -> list[tuple[UUID, str, str]]:
    """Los productos propios que son esto mismo escrito de otra forma: (id, nombre, unidad). En un repuesto tienen que
    coincidir nombre, modelo y rodado (el tipo no: lo adivina quien carga); en una silobolsa u otro, el nombre. El modelo
    es un código: «Ranger XLS» no es «Ranger XL». Puede haber más de uno (dos tipos, o cargados antes de esta regla).
    Los dados de baja, solo si no hay otro."""
    if categoria == "repuesto":
        condicion = ("app.normalizar(modelo) = app.normalizar(%s) and app.normalizar(rodado) = app.normalizar(%s)")
        valores = (modelo, rodado)
    else:
        condicion = "concentracion_pct is not distinct from %s and formulacion is not distinct from %s"
        valores = (concentracion, formulacion)
    filas = conn.execute(
        "select id, nombre, unidad, activo from producto where establecimiento_id = app.establecimiento_id() "
        f"and categoria = %s and app.clave_nombre(nombre) = app.clave_nombre(%s) and {condicion} "
        "order by creado_en, id", (categoria, nombre, *valores)).fetchall()
    return [f[:3] for f in filas if f[3]] or [f[:3] for f in filas]


def _repetido(su_unidad: str, unidad: str):
    # En una labor lo que va por unidad o metro no aparece: sin decir la unidad, «ya hay uno» no se entendería.
    por = f", que se cuenta por {POR[su_unidad]}" if su_unidad != unidad else ""
    raise ErrorValidacion(f"Ya hay un producto con ese nombre{por}.", "nombre")


def nombre_si_ya_estaba(conn: psycopg.Connection, producto_id: UUID) -> str | None:
    """El nombre de un producto que existía antes de esta transacción; None si se acaba de crear. Para decir, antes de
    confirmar una compra, que se suma a uno que ya está."""
    fila = conn.execute(
        "select app.nombre_visible(nombre, concentracion_pct) from producto "
        "where id = %s and establecimiento_id = app.establecimiento_id() and creado_en <> now()",
        (producto_id,)).fetchone()
    return fila[0] if fila else None


_DE_RELLENO = re.compile(r"\b(?:el|la|los|las|un|una|de|del|para)\b", re.IGNORECASE)


def los_que_son(conn: psycopg.Connection, dicho: str, candidatos: list[tuple]) -> list:
    """Cuáles de los candidatos (clave, nombres, modelo, rodado) son lo dicho, escrito igual salvo mayúsculas, tildes,
    plural y artículos: por su nombre o un alias, solo o con el modelo y el rodado. Lo que se parece sin ser igual
    (otra medida, otro modelo, otro vehículo) no entra: para eso se pregunta. El modelo y el rodado son códigos: tienen
    que estar dichos tal cual."""
    textos, duenos, detalles = [dicho], [None], [""]
    for clave, nombres, modelo, rodado in candidatos:
        detalle = [x for x in (modelo, rodado, modelo and rodado and f"{modelo} {rodado}",
                               modelo and rodado and f"{rodado} {modelo}") if x]
        for t, d in (*((n, "") for n in nombres), *((f"{n} {d}", d) for n in nombres for d in detalle)):
            textos.append(t)
            duenos.append(clave)
            detalles.append(d)
    limpios = [[_DE_RELLENO.sub(" ", t) for t in x] for x in (textos, detalles)]
    claves = conn.execute(
        "select app.clave_nombre(t), d = '' or string_to_array(app.normalizar(d), ' ') "
        "  <@ string_to_array(app.normalizar(%s), ' ') "
        "from unnest(%s::text[], %s::text[]) with ordinality as u(t, d, n) order by n",
        (limpios[0][0], *limpios)).fetchall()
    dicha = claves[0][0]
    iguales = []
    for dueno, (clave, detalle_dicho) in zip(duenos[1:], claves[1:], strict=True):
        if dicha and clave == dicha and detalle_dicho and dueno not in iguales:
            iguales.append(dueno)
    return iguales


def propios_que_son(conn: psycopg.Connection, dicho: str) -> list[Encontrado]:
    """Las silobolsas, repuestos y otros del establecimiento que son lo dicho (ver los_que_son)."""
    filas = conn.execute(
        "select id, nombre, alias, case when categoria = 'repuesto' then modelo end, rodado from producto "
        "where establecimiento_id = app.establecimiento_id() and activo and categoria = any(%s) "
        "order by creado_en, id", (list(SE_SUMAN),)).fetchall()
    return [obtener_producto(conn, i)
            for i in los_que_son(conn, dicho, [(f[0], [f[1], *(f[2] or [])], f[3], f[4]) for f in filas])]


def propios_parecidos(conn: psycopg.Connection, dicho: str) -> list[Encontrado]:
    """Las silobolsas, repuestos y otros del establecimiento que comparten alguna palabra con lo dicho («filtro»: el de
    aceite y el de aire). Son para preguntar cuál, nunca para elegir solos."""
    filas = conn.execute(
        "select id from producto where establecimiento_id = app.establecimiento_id() and activo and categoria = any(%s) "
        "and string_to_array(app.clave_nombre(concat_ws(' ', nombre, modelo, rodado)), ' ') && array("
        "  select p from unnest(string_to_array(app.clave_nombre(%s), ' ')) p where length(p) >= 3) "
        "order by categoria, lower(nombre), creado_en", (list(SE_SUMAN), _DE_RELLENO.sub(" ", dicho))).fetchall()
    return [obtener_producto(conn, f[0]) for f in filas][:RESULTADOS]


def fijar_precio_pendiente(conn: psycopg.Connection, producto_id: UUID, precio_usd) -> None:
    """El dueño fija el precio de un producto que quedó pendiente (RN-30); la base completa las labores y los usos que
    se cargaron sin él (RN-10)."""
    precio = numero(precio_usd, "precio_usd", "el precio", cero=True, maximo=PRECIO_MAXIMO)
    obtener_producto(conn, producto_id)          # 404 si no existe o es de otro establecimiento
    try:
        with errores_de_la_base():
            conn.execute("select app.fijar_precio_pendiente(%s, %s)", (producto_id, precio))
    except ErrorValidacion as e:
        if "ya tiene precio" in str(e):
            raise ErrorValidacion("El producto ya tiene precio.", "precio_usd") from None
        raise


def cambiar_precio(conn: psycopg.Connection, producto_id: UUID, precio_usd) -> None:
    """Cambia el precio de referencia de un producto, tenga precio o esté pendiente (RN-30; decisión del 13/12/2026).
    El dueño, o el encargado con los costos habilitados. Queda una fila por cambio (precio_producto); la base completa
    las labores y los usos que se cargaron sin precio y no toca los que ya tenían (RN-10)."""
    precio = numero(precio_usd, "precio_usd", "el precio", cero=True, maximo=PRECIO_MAXIMO)
    obtener_producto(conn, producto_id)          # 404 si no existe o es de otro establecimiento
    try:
        with errores_de_la_base():
            conn.execute("select app.cambiar_precio_producto(%s, %s)", (producto_id, precio))
    except SinPermiso:
        raise SinPermiso("Solo el dueño o quien ve los costos puede cambiar el precio de un producto.") from None


def avisos_precio(conn: psycopg.Connection, producto_id: UUID, precio_usd) -> list[str]:
    """RB-29: avisa, sin frenar, si un precio se aleja más de 5 veces (arriba o abajo) del promedio del producto o,
    si no tiene, de su precio de catálogo. Para el paso de revisar de quien carga un precio (compras, cambiar el
    precio); quien lo carga ya lo está viendo, así que el aviso muestra la referencia."""
    precio = numero(precio_usd, "precio_usd", "el precio", cero=True, maximo=PRECIO_MAXIMO)
    fila = conn.execute(
        "select p.unidad, p.precio_promedio_usd, c.precio_referencia_usd from producto p "
        "left join catalogo_producto c on c.id = p.catalogo_id "
        "where p.id = %s and p.establecimiento_id = app.establecimiento_id()", (producto_id,)).fetchone()
    if fila is None:
        raise NoExiste("El producto no existe.")
    unidad, promedio, catalogo = fila
    referencia, que = (promedio, "El promedio") if promedio else (catalogo, "El precio de catálogo")
    if not referencia or not (precio > referencia * FACTOR_RARO or precio * FACTOR_RARO < referencia):
        return []
    por = POR[unidad]
    return [f"¿US$ {_plata(precio)} por {por}? {que} es US$ {_plata(referencia)}."]


def _plata(valor: Decimal) -> str:
    """US$ con coma decimal y punto de miles: 1.250,5 → "1.250,50"."""
    return f"{valor:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
