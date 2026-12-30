"""Configuración por variables de entorno (RNF-21). Ninguna clave va en el código."""
import os
import pathlib
from dataclasses import dataclass, field


def cargar_env_local(ruta: pathlib.Path | None = None) -> None:
    """Para desarrollo: lee backend/.env sin pisar lo que ya está en el entorno. En Render no hay .env."""
    ruta = ruta or pathlib.Path(__file__).resolve().parents[1] / ".env"
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip())


def _minutos(texto: str) -> int:
    """Cada cuánto se vuelve a pedir el pronóstico: de 30 a 60 minutos. Un valor mal escrito no frena el arranque."""
    try:
        return min(max(int(texto), 30), 60)
    except ValueError:
        return 60


@dataclass(frozen=True)
class Config:
    database_url: str
    whatsapp_token: str
    whatsapp_phone_number_id: str
    whatsapp_app_secret: str
    whatsapp_verify_token: str
    whatsapp_api_version: str
    anthropic_api_key: str
    worker: bool
    supabase_url: str | None
    supabase_jwt_secret: str | None
    origenes_panel: tuple[str, ...]
    supabase_clave_publicable: str | None = None
    bot_audios_email: str | None = None
    bot_audios_password: str | None = None
    elevenlabs_api_key: str | None = None
    supabase_clave_secreta: str | None = field(default=None, repr=False)
    weatherapi_key: str | None = field(default=None, repr=False)
    pronostico_minutos: int = 60
    bot_telefono: str | None = None
    panel_url: str = "https://micampo-panel.pages.dev/inicio"   # el bot lo nombra en su ayuda
    modelo: str = "claude-sonnet-5-5"                              # MICAMPO_MODELO: uno de modelo_claude.PRECIOS
    version: str | None = None                                     # el commit que corre; lo dice /salud

    @property
    def guarda_audios(self) -> bool:
        return all((self.supabase_url, self.supabase_clave_publicable, self.bot_audios_email, self.bot_audios_password))

    @classmethod
    def desde_entorno(cls) -> "Config":
        def requerida(nombre: str) -> str:
            valor = os.environ.get(nombre, "").strip()
            if not valor:
                raise RuntimeError(f"falta la variable de entorno {nombre}")
            return valor

        return cls(
            database_url=requerida("DATABASE_URL"),
            whatsapp_token=requerida("WHATSAPP_TOKEN"),
            whatsapp_phone_number_id=requerida("WHATSAPP_PHONE_NUMBER_ID"),
            whatsapp_app_secret=requerida("WHATSAPP_APP_SECRET"),
            whatsapp_verify_token=requerida("WHATSAPP_VERIFY_TOKEN"),
            whatsapp_api_version=os.environ.get("WHATSAPP_API_VERSION", "v23.0"),
            anthropic_api_key=requerida("ANTHROPIC_API_KEY"),
            worker=os.environ.get("BOT_WORKER", "1") != "0",
            # Panel: SUPABASE_URL para verificar los tokens con el JWKS del proyecto; SUPABASE_JWT_SECRET solo si
            # el proyecto todavía firma con el secreto compartido (HS256).
            supabase_url=os.environ.get("SUPABASE_URL", "").strip() or None,
            supabase_jwt_secret=os.environ.get("SUPABASE_JWT_SECRET", "").strip() or None,
            origenes_panel=tuple(o.strip() for o in os.environ.get("PANEL_ORIGENES", "").split(",") if o.strip()),
            # Audios del bot (RB-03): usuario técnico de Supabase que solo sube y lee en la carpeta de audios. Nunca
            # la clave secreta. Sin las tres, el servicio arranca igual pero no guarda los audios.
            supabase_clave_publicable=os.environ.get("SUPABASE_PUBLISHABLE_KEY", "").strip() or None,
            bot_audios_email=os.environ.get("BOT_AUDIOS_EMAIL", "").strip() or None,
            bot_audios_password=os.environ.get("BOT_AUDIOS_PASSWORD", "").strip() or None,
            # Transcripción de audios (RB-04). Sin la clave, el bot contesta que todavía no escucha audios.
            elevenlabs_api_key=os.environ.get("ELEVENLABS_API_KEY", "").strip() or None,
            # Crear cuentas (RF-23): la clave secreta (sb_secret_...), que usa solo micampo.cuentas_auth. Sin ella, el
            # panel avisa que por ahora no se pueden crear cuentas.
            supabase_clave_secreta=os.environ.get("SUPABASE_SECRET_KEY", "").strip() or None,
            # Pronóstico (RF-46), de WeatherAPI.com. Sin la clave, el panel y el bot dicen que no está disponible.
            weatherapi_key=os.environ.get("WEATHERAPI_KEY", "").strip() or None,
            pronostico_minutos=_minutos(os.environ.get("PRONOSTICO_MINUTOS", "")),
            # El número del bot, para el botón "Abrir WhatsApp" del panel. Sin él, el panel muestra solo el código.
            bot_telefono=os.environ.get("BOT_TELEFONO", "").strip() or None,
            panel_url=os.environ.get("PANEL_URL", "").strip() or cls.panel_url,
            modelo=os.environ.get("MICAMPO_MODELO", "").strip() or cls.modelo,
            # Las ponen solos Northflank y Render: no se cargan a mano. En otro lado, la versión queda sin decir.
            version=(os.environ.get("NF_DEPLOYMENT_SHA", "").strip()
                     or os.environ.get("RENDER_GIT_COMMIT", "").strip() or None),
        )
