"""El PDF de la orden del plaguero: una hoja A4 (mejoras de diciembre, pantalla 2c).

Se arma cada vez que se pide, con los datos de la orden guardada: no se guarda ningún archivo. La letra es la del panel
(Archivo, licencia en micampo/fuentes): las que trae el formato no tienen símbolos como "™", que aparecen en nombres de
productos. Medidas en milímetros.
"""
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import MethodReturnValue

from micampo.operaciones.comun import numero_legible
from micampo.operaciones.ordenes import NOMBRE_EQUIPO, OrdenCargada
from micampo.operaciones.tachadas import resumen, titulos

_FUENTES = Path(__file__).resolve().parent.parent / "fuentes"
_TINTA, _VERDE, _AMARILLO, _GRIS = (22, 41, 26), (31, 92, 45), (255, 245, 209), (117, 135, 108)
_MARGEN, _ANCHO, _ALTO = 15, 180, 297
_FILA = 9.2


def nombre_archivo(o: OrdenCargada) -> str:
    return f"{o.nombre}.pdf"


class _Hoja(FPDF):
    def __init__(self):
        super().__init__(format="A4")
        self.set_auto_page_break(False)          # siempre una sola hoja
        self.set_margin(0)
        self.c_margin = 0
        for estilo, peso in (("", 400), ("B", 700)):
            self.add_font("Archivo", estilo, _FUENTES / f"archivo-{peso}.ttf")
        self.add_page()

    def texto(self, x: float, y: float, ancho: float, alto: float, texto: str, tamano: float, *, negrita: bool = False,
              color=_TINTA, derecha: bool = False, renglones: int = 1, minimo: float = 6.5) -> None:
        """Un texto dentro de su caja, centrado en alto. Si no entra se achica y, si hay lugar, pasa a otro renglón;
        lo que ni así entra se corta con "…"."""
        self.set_text_color(*color)
        texto = " ".join(texto.split())
        while True:
            self.set_font("Archivo", "B" if negrita else "", tamano)
            paso = tamano * 0.42                 # alto de renglón, en mm
            lineas = self.multi_cell(ancho, paso, texto, align="L", dry_run=True, output=MethodReturnValue.LINES)
            if len(lineas) <= 1 or (len(lineas) <= renglones and paso * len(lineas) <= alto):
                break
            if tamano <= minimo:
                lineas = lineas[:renglones]
                while lineas[-1] and self.get_string_width(lineas[-1] + "…") > ancho:
                    lineas[-1] = lineas[-1][:-1]
                lineas[-1] = lineas[-1].rstrip() + "…"
                break
            tamano -= 0.5
        arriba = y + (alto - paso * len(lineas)) / 2
        for n, linea in enumerate(lineas):
            self.set_xy(x, arriba + n * paso)
            self.cell(ancho, paso, linea, align="R" if derecha else "L")

    def linea(self, x: float, y: float, ancho: float, grosor: float, color) -> None:
        self.set_draw_color(*color)
        self.set_line_width(grosor)
        self.line(x, y, x + ancho, y)


def generar_pdf(o: OrdenCargada) -> bytes:
    t = o.tachadas
    h = _Hoja()
    h.set_creation_date(o.creado_en)             # la misma orden da siempre el mismo archivo
    h.set_title(f"{o.nombre}: {o.lote}")
    h.set_lang("es-AR")
    x = _MARGEN

    # Encabezado
    h.texto(x, 15, 130, 12, "Orden de pulverización", 28, negrita=True)
    h.texto(x, 28, 130, 6, o.establecimiento, 13.5)
    h.texto(x + 130, 21, 50, 6, o.nombre, 13.5, negrita=True, derecha=True)
    h.texto(x + 130, 28, 50, 6, f"{o.fecha:%d/%m/%Y}", 13.5, derecha=True)
    h.linea(x, 38, _ANCHO, 1, _VERDE)

    # Datos, en dos filas de tres
    datos = [("Campo", o.campo), ("Lote", o.lote), ("Superficie", f"{numero_legible(o.ha)} ha"),
             ("Equipo", NOMBRE_EQUIPO[o.equipo]), ("Tanque", f"{numero_legible(o.tanque_l)} l" if o.tanque_l else "Sin indicar"),
             ("Caldo", f"{numero_legible(t.caldo_ha)} l/ha" if t.caldo_ha else "Sin indicar")]
    for n, (rotulo, valor) in enumerate(datos):
        cx, cy = x + (n % 3) * 61, 45 + (n // 3) * 15
        h.texto(cx, cy, 57, 5, rotulo, 11.5)
        h.texto(cx, cy + 5, 57, 7, valor, 14, negrita=True, renglones=2)

    # Cuántas tachadas
    h.set_fill_color(*_AMARILLO)
    h.rect(x, 77, _ANCHO, 14, style="F", round_corners=True, corner_radius=3)
    h.texto(x + 5, 77, _ANCHO - 10, 14, resumen(t), 18, negrita=True)

    # Qué va en cada una: una columna por medida, y lo que sobra es para el nombre
    por_tachada = titulos(t)
    ancho = 34 if len(por_tachada) < 3 else 27 if len(por_tachada) == 3 else 23
    mezcladas = any(i.por_tachada is not None for i in o.insumos)      # unas por ha y otras por tachada: cada una dice cuál
    columnas = [("Dosis" if mezcladas else "Dosis por ha", 27 if ancho > 30 else 22, False, "dosis"), *((c, ancho, True, n) for n, c in enumerate(por_tachada)),
                ("Total", 30 if ancho > 30 else 24, False, "total")]
    nombre_ancho = _ANCHO - sum(c[1] for c in columnas)
    y = 97
    h.set_fill_color(*_VERDE)
    h.rect(x, y, _ANCHO, 13, style="F")
    h.texto(x + 2.5, y, nombre_ancho - 4, 13, "Producto", 11.5, negrita=True, color=(255, 255, 255))
    cx = x + nombre_ancho
    for titulo, ancho, _, _ in columnas:
        h.texto(cx, y, ancho - 2.5, 13, titulo, 11.5, negrita=True, color=(255, 255, 255), derecha=True, renglones=2)
        cx += ancho
    y += 13
    filas = [(i.producto, i.unidad, i.dosis_ha, i, f) for i, f in zip(o.insumos, t.productos)]
    if t.agua:
        filas.append(("Agua", "l", t.agua_ha, None, t.agua))
    for producto, unidad, dosis, i, f in filas:
        por = "tachada" if i and i.por_tachada is not None else "ha"
        dosis = i.por_tachada if por == "tachada" else dosis
        h.texto(x + 2.5, y, nombre_ancho - 4, _FILA, producto, 12.5, negrita=True, renglones=2)
        cx = x + nombre_ancho
        for _, ancho, negrita, cual in columnas:
            valor, decimales = (dosis, 4) if cual == "dosis" else (f.total if cual == "total" else f.partes[cual], 3)
            de_mas = (f"/{por}" if mezcladas else "") if cual == "dosis" else f" ({i.envases})" if i and i.envase and cual != "total" else ""
            h.texto(cx, y, ancho - 2.5, _FILA, f"{numero_legible(valor, decimales)} {unidad}{de_mas}", 12.5, negrita=negrita,
                    derecha=True, renglones=2 if de_mas else 1)
            cx += ancho
        y += _FILA
        h.linea(x, y, _ANCHO, 0.25, _GRIS)

    if not t.agua:
        h.texto(x + 2.5, y, _ANCHO - 5, _FILA, "Agua: hasta completar cada tachada", 12.5)
        y += _FILA

    # Para completar a mano
    h.texto(x, y + 5, _ANCHO, 6, "Observaciones", 13.5, negrita=True)
    for n in (1, 2):
        h.linea(x, y + 10 + n * 8.5, _ANCHO, 0.3, _GRIS)
    for n, rotulo in enumerate(("Fecha y hora de aplicación", "Viento y temperatura", "Firma del aplicador")):
        h.linea(x + n * 62.5, _ALTO - 23, 55, 0.5, _TINTA)
        h.texto(x + n * 62.5, _ALTO - 21, 55, 5, rotulo, 11.5)
    return bytes(h.output())
