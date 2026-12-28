"""Fixtures de los tests del bot: base de prueba, canal y modelo falsos, y un reloj que se puede mover."""
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import pytest
from micampo.bot.canal import Opcion
from micampo.bot.modelo import Clasificacion, FragmentoCarga, Uso
from micampo.bot.worker import Worker
from micampo.db import crear_pool
from micampo.fechas import ZONA


@dataclass
class Enviado:
    telefono: str
    texto: str
    opciones: list[str] | None = None
    botones: list[Opcion] = field(default_factory=list)
    documento: tuple[str, bytes, str] | None = None    # nombre, contenido y tipo


class CanalFalso:
    nombre = "falso"

    def __init__(self):
        self.enviados: list[Enviado] = []
        self.escribiendo: list[str] = []        # id de WhatsApp de cada mensaje con "escribiendo…"
        self.subidos: list[tuple[str, bytes, str]] = []     # nombre, contenido y tipo; el id es su lugar en la lista

    def _mandado(self, enviado: Enviado):
        self.enviados.append(enviado)

    def enviar_texto(self, telefono, texto):
        self._mandado(Enviado(telefono, texto))

    def enviar_opciones(self, telefono, texto, opciones: list[Opcion]):
        self._mandado(Enviado(telefono, texto, [o.titulo for o in opciones], list(opciones)))

    def subir_documento(self, nombre, contenido, tipo_mime):
        self.subidos.append((nombre, contenido, tipo_mime))
        return str(len(self.subidos) - 1)

    def enviar_documento(self, telefono, nombre, documento_id):
        assert self.subidos[int(documento_id)][0] == nombre
        self._mandado(Enviado(telefono, "", documento=self.subidos[int(documento_id)]))

    def mostrar_escribiendo(self, id_canal):
        self.escribiendo.append(id_canal)

    def recordar_audio(self, media_id, url, tipo_mime):
        pass

    def descargar_media(self, media_id):
        raise NotImplementedError

    def textos(self, telefono=None):
        return [e.texto for e in self.enviados if telefono is None or e.telefono == telefono]

    def ultimo(self):
        return self.enviados[-1]


_FECHA = re.compile(r"\b(\d{1,2}/\d{1,2}(?:/\d{2,4})?|hoy|ayer|anoche|anteayer|la semana que viene|hace \d+ d[ií]as|"
                    r"el (?:lunes|martes|miércoles|jueves|viernes|sábado|domingo|\d{1,2}))\b", re.IGNORECASE)
_FECHA_BARRA = re.compile(r"\b(\d{1,2}/\d{1,2}(?:/\d{2,4})?)\b")
_MM = re.compile(r"(\d+(?:[.,]\d+)?)")


@dataclass
class ModeloFalso:
    """Reglas fijas que imitan al clasificador y al extractor. `clasificaciones` fuerza una respuesta por texto y
    `extracciones` lo que devuelve el extractor para un texto (labores y gasoil; lo que no esté, todo en null)."""
    version_prompt: str = "prueba"
    version_modelos: str = "falso-1"
    clasificaciones: dict[str, Clasificacion] = field(default_factory=dict)
    extracciones: dict[str, dict] = field(default_factory=dict)
    interpretaciones: dict[str, dict] = field(default_factory=dict)   # accion y opcion por texto de respuesta
    consultas: dict[str, dict] = field(default_factory=dict)          # consulta y producto elegidos por texto
    elecciones: dict[str, dict] = field(default_factory=dict)         # accion y cargas elegidas por texto
    listas: list[tuple[str, list[str]]] = field(default_factory=list)  # (modo, lista) que recibió elegir_cargas
    llamadas: list[tuple] = field(default_factory=list)
    preguntas: list[str | None] = field(default_factory=list)          # la pregunta que recibió cada extracción
    contextos: list[tuple[str, str | None]] = field(default_factory=list)   # (llamada, contexto que recibió)
    documento: dict | None = None                          # lo que "lee" en una foto o un PDF
    falla: Exception | None = None

    def _uso(self):
        return Uso("falso", "falso-1", 100, 10, __import__("decimal").Decimal("0.000015"), 5)

    def clasificar(self, texto, contexto=None):
        self.llamadas.append(("clasificar", texto))
        self.contextos.append(("clasificar", contexto))
        if self.falla:
            raise self.falla
        if texto in self.clasificaciones:
            return self.clasificaciones[texto], self._uso()
        t = texto.lower()
        if re.search(r"me equivoqu|borr[aá] la|cargaste|correg[ií] la", t):
            return Clasificacion("modificar"), self._uso()
        if "gasoil" in t:
            return Clasificacion("carga", [FragmentoCarga("combustible", texto)]), self._uso()
        if re.search(r"pulveri|fumig|sembr|fertiliz|carpi|disco|rastra|rolo|labor", t):
            return Clasificacion("carga", [FragmentoCarga("labor", texto)]), self._uso()
        if "cosech" in t:
            return Clasificacion("carga", [FragmentoCarga("cosecha", texto)]), self._uso()
        if "compr" in t:
            return Clasificacion("carga", [FragmentoCarga("compra", texto)]), self._uso()
        if re.search(r"qu[eé] puedo cargar|^ayuda", t):
            return Clasificacion("ayuda"), self._uso()
        if "cuánto" in t or "cuanto" in t or re.search(r"stock|repuestos|qu[eé] hay", t):
            return Clasificacion("consulta"), self._uso()
        if re.search(r"llovi|llovió|\bmm\b|cayeron", t):
            return Clasificacion("carga", [FragmentoCarga("lluvia", texto)]), self._uso()
        return Clasificacion("otro"), self._uso()

    def elegir_consulta(self, texto, contexto=None):
        self.llamadas.append(("elegir_consulta", texto))
        self.contextos.append(("elegir_consulta", contexto))
        t = texto.lower()
        eleccion = {"consulta": "lluvia", "producto": None, "periodo": "este_mes", "mes": None, "anio": None,
                    "dias": None, "lote": None, "campo": None, "pregunta": None, "tipo_labor": None,
                    "cultivo": None, "campana": None, "estado_ciclo": None, "tipo_carga": None, "comparar": None,
                    "anio_comparar": None}
        if texto in self.consultas:                       # el modelo elige lo que el test le dice
            eleccion.update({"periodo": None, **self.consultas[texto]})
        elif "vend" in t or "margen" in t:
            eleccion.update(consulta="no_disponible", periodo=None)
        elif "mes pasado" in t:
            eleccion["periodo"] = "mes_pasado"
        elif "octubre" in t:
            eleccion.update(periodo="mes", mes=10)
        elif "semana" in t:
            eleccion["periodo"] = "esta_semana"
        elif "en 2030" in t:
            eleccion.update(periodo="anio", anio=2030)
        return eleccion, self._uso()

    def elegir_cargas(self, texto, cargas, modo, contexto=None):
        """Lo que diga `elecciones`; si no, «la N» o «el N» es la carga N (corregir) y si no, no se sabe."""
        self.llamadas.append(("elegir_cargas", modo, texto))
        self.contextos.append(("elegir_cargas", contexto))
        self.listas.append((modo, list(cargas)))
        if texto in self.elecciones:
            return dict(self.elecciones[texto]), self._uso()
        n = re.search(r"\b(?:la|el) (\d)\b", texto.lower())
        if n:
            return {"accion": "corregir", "cargas": [int(n.group(1))]}, self._uso()
        return {"accion": "no_se_entiende" if modo == "pendientes" else "no_se_sabe", "cargas": []}, self._uso()

    def leer_documento(self, sistema, contenido, esquema):
        self.llamadas.append(("leer_documento", contenido))
        if self.falla:
            raise self.falla
        return dict(self.documento), self._uso()

    def extraer(self, tipo, texto, actual=None, pregunta=None, contexto=None):
        self.llamadas.append(("extraer", tipo, texto, actual))
        self.contextos.append(("extraer", contexto))
        self.preguntas.append(pregunta)
        if tipo != "lluvia" or texto in self.extracciones:
            datos = dict(self.extracciones.get(texto, {}))
        else:
            fecha = _FECHA_BARRA.search(texto) or _FECHA.search(texto)
            sin_fecha = _FECHA.sub(" ", _FECHA_BARRA.sub(" ", texto))
            mm = _MM.search(sin_fecha)
            datos = {"mm": float(mm.group(1).replace(",", ".")) if mm else None,
                     "fecha_dicha": fecha.group(1) if fecha else None}
        if pregunta is not None:
            datos = {"accion": "responde", "opcion": None, **datos, **self.interpretaciones.get(texto, {})}
        return datos, self._uso()


class Reloj:
    def __init__(self):
        self.momento = datetime(2026, 12, 3, 10, 0, tzinfo=ZONA)   # jueves 3/12/2026

    def __call__(self):
        return self.momento

    def avanzar(self, **kwargs):
        self.momento += timedelta(**kwargs)


@pytest.fixture(scope="session")
def pool(app_url):
    p = crear_pool(app_url)
    yield p
    p.close()


@pytest.fixture(autouse=True)
def cola_limpia(admin):
    """Los mensajes que dejaron otros tests no deben mezclarse con la cola de este."""
    admin.execute("update mensaje_bot set estado = 'ejecutado' "
                  "where estado in ('recibido', 'procesando', 'esperando_confirmacion', 'en_espera')")


@pytest.fixture
def canal():
    return CanalFalso()


@pytest.fixture
def modelo():
    return ModeloFalso()


@pytest.fixture
def reloj():
    return Reloj()


@pytest.fixture
def worker(pool, canal, modelo, reloj):
    return Worker(pool, canal, modelo, reloj)


@pytest.fixture
def enviar(admin, reloj):
    """Simula un mensaje que llega por el webhook. Devuelve el id del mensaje en la base."""
    def _enviar(telefono, texto=None, *, id_canal=None, enviado_en=None, tipo="texto", media_id=None):
        momento = enviado_en or reloj() - timedelta(seconds=5)
        return admin.execute(
            "select mensaje_id from app.encolar_mensaje('whatsapp', %s, %s, %s, %s, %s, %s)",
            (id_canal or f"wamid.{uuid.uuid4().hex}", telefono.removeprefix("+"), tipo, texto, media_id, momento),
        ).fetchone()[0]
    return _enviar
