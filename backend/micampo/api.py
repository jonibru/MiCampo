"""API del backend: webhook de WhatsApp, API del panel y salud (RB-01, RNF-16, RNF-19, RNF-21).

El webhook verifica la firma, encola los mensajes y responde 200 enseguida; el worker los procesa en segundo plano,
en el mismo servicio (Parte 2, sección 1). Si la base falla al encolar, responde 500 para que Meta reintente
(RNF-08); la cola no repite un mismo id de mensaje (RB-02). Los rechazos (firma inválida, cuerpo roto) y las fallas al
encolar quedan en error_sistema, agrupados por día y motivo (micampo.bot.errores).

Para correrlo:  uvicorn --factory micampo.api:crear_app_desde_entorno
"""
import json
import logging
import threading
import time
from collections.abc import Callable, Sequence
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from psycopg_pool import ConnectionPool

from micampo.bot.audios import Almacen
from micampo.bot.canal import Canal
from micampo.bot.modelo import ModeloLenguaje, Transcriptor
from micampo.bot.whatsapp import parsear_webhook, verificar_firma
from micampo.bot.worker import Worker
from micampo.cuentas_auth import Cuentas
from micampo.db import transaccion
from micampo.fechas import ahora
from micampo.panel import rutas as rutas_panel
from micampo.panel.auth import VerificadorTokens
from micampo.panel.limites import MAXIMO_ALTAS, VENTANA_ALTAS, LimiteCuerpo, LimitePedidos
from micampo.pronostico import Pronostico, WeatherApi

log = logging.getLogger(__name__)


def crear_app(pool: ConnectionPool, canal: Canal, modelo: ModeloLenguaje, secreto_app: str, verify_token: str,
              con_worker: bool = True, verificador: VerificadorTokens | None = None,
              origenes_panel: Sequence[str] = (), reloj: Callable[[], datetime] = ahora,
              almacen: Almacen | None = None, almacen_documentos: Almacen | None = None,
              transcriptor: Transcriptor | None = None,
              limite_pedidos: LimitePedidos | None = None, panel_url: str | None = None,
              saludar: bool = False, cuentas: Cuentas | None = None, limite_altas: LimitePedidos | None = None,
              bot_telefono: str | None = None, version: str | None = None, pronostico: Pronostico | None = None) -> FastAPI:
    """origenes_panel: las direcciones desde las que el navegador puede llamar a /api (CORS); sin ninguna, solo
    el mismo origen. panel_url: el link que nombra la ayuda del bot. saludar: el primer mensaje del día empieza con
    "Hola {nombre}". limite_pedidos: por cuenta del panel; por defecto, 300 por minuto (micampo.panel.limites).
    cuentas: crea las cuentas de Supabase Auth; sin ella no hay altas (RF-23). limite_altas: intentos de alta, entre
    todos. bot_telefono: el número del bot, para el link de WhatsApp del panel. version: el commit que corre, para
    /salud. pronostico: el de cada campo y la ventana de pulverización; sin él, el panel y el bot dicen que no está
    disponible."""
    aviso, parar = threading.Event(), threading.Event()
    worker = Worker(pool, canal, modelo, reloj, almacen, transcriptor, panel_url, saludar, almacen_documentos,
                    pronostico)

    @asynccontextmanager
    async def ciclo_de_vida(_app: FastAPI):
        hilos = worker.arrancar(aviso, parar) if con_worker else []
        yield
        parar.set()
        aviso.set()
        limite = time.monotonic() + 10          # entre todos, para no pasarse de lo que espera el servidor
        for hilo in hilos:
            hilo.join(timeout=max(0.0, limite - time.monotonic()))

    app = FastAPI(title="Mi Campo", lifespan=ciclo_de_vida)
    app.state.worker = worker
    app.state.aviso = aviso
    if origenes_panel:
        app.add_middleware(CORSMiddleware, allow_origins=list(origenes_panel), allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                           allow_headers=["Authorization", "Content-Type", "X-Establecimiento-Id", "Idempotency-Key"],
                           expose_headers=["Retry-After"])   # el panel espera eso antes de reintentar
    app.add_middleware(LimiteCuerpo)            # 1 MB por pedido, también el webhook
    rutas_panel.instalar(app, pool, verificador or VerificadorTokens(), reloj, limite_pedidos or LimitePedidos(),
                         cuentas, limite_altas or LimitePedidos(MAXIMO_ALTAS, VENTANA_ALTAS), bot_telefono, pronostico)

    @app.get("/salud")
    def salud():
        """Si la base responde, y qué commit corre: un backend viejo también contesta ok. Lo mira la acción que
        publica (herramientas/publicar_backend.py)."""
        try:
            with transaccion(pool) as conn:
                conn.execute("select 1")
        except Exception:  # noqa: BLE001
            log.exception("la base no responde")
            return JSONResponse({"ok": False, "version": version}, status_code=503)
        return {"ok": True, "version": version}

    @app.get("/webhook/whatsapp")
    def verificar_webhook(request: Request):
        """Meta verifica la URL una vez, con el token propio que se carga en su consola."""
        p = request.query_params
        if p.get("hub.mode") == "subscribe" and verify_token and p.get("hub.verify_token") == verify_token:
            return PlainTextResponse(p.get("hub.challenge", ""))
        return Response(status_code=403)

    @app.post("/webhook/whatsapp")
    async def recibir_webhook(request: Request):
        cuerpo = await request.body()
        if not verificar_firma(cuerpo, request.headers.get("x-hub-signature-256"), secreto_app):
            log.warning("webhook con firma inválida")
            worker.errores_sistema.registrar("webhook", "firma inválida", 401)
            return Response(status_code=401)
        try:
            mensajes = parsear_webhook(json.loads(cuerpo))
        except (ValueError, TypeError, KeyError) as e:
            log.warning("webhook con un cuerpo que no se puede leer: %s", type(e).__name__)
            worker.errores_sistema.registrar("webhook", f"cuerpo que no se puede leer: {type(e).__name__}", 400)
            return Response(status_code=400)
        if mensajes:
            for m in mensajes:          # antes de encolar: apenas entra a la cola, un worker libre lo toma
                if m.media_url:                 # un documento siempre trae su tipo (parsear_webhook)
                    canal.recordar_audio(m.media_id, m.media_url, m.media_tipo or "audio/ogg")
            try:
                with transaccion(pool) as conn:
                    for m in mensajes:
                        conn.execute("select * from app.encolar_mensaje(%s, %s, %s, %s, %s, %s, %s)",
                                     ("whatsapp", m.id_canal, m.telefono, m.tipo, m.texto, m.media_id, m.enviado_en))
            except Exception as e:  # noqa: BLE001
                log.exception("no se pudieron encolar los mensajes")
                worker.errores_sistema.registrar("webhook", f"no se pudieron encolar los mensajes: {type(e).__name__}", 500)
                return Response(status_code=500)
            aviso.set()
        return {"ok": True}

    return app


def preparar_registros() -> None:
    logging.basicConfig(level=logging.INFO, format='{"nivel": "%(levelname)s", "origen": "%(name)s", "mensaje": "%(message)s"}')
    logging.getLogger("fontTools").setLevel(logging.WARNING)      # anota unas 34 líneas por cada PDF


def crear_app_desde_entorno() -> FastAPI:
    from micampo.bot.audios import CARPETA_DOCUMENTOS, AlmacenSupabase
    from micampo.bot.modelo_claude import ModeloClaude
    from micampo.bot.transcripcion_elevenlabs import TranscriptorElevenLabs
    from micampo.bot.whatsapp import CanalWhatsApp
    from micampo.config import Config, cargar_env_local
    from micampo.cuentas_auth import CuentasSupabase
    from micampo.db import crear_pool

    preparar_registros()
    cargar_env_local()
    config = Config.desde_entorno()
    almacen = almacen_documentos = None
    if config.guarda_audios:
        acceso = (config.supabase_url, config.supabase_clave_publicable, config.bot_audios_email,
                  config.bot_audios_password)
        almacen, almacen_documentos = AlmacenSupabase(*acceso), AlmacenSupabase(*acceso, carpeta=CARPETA_DOCUMENTOS)
    else:
        log.warning("los audios y los documentos del bot no se guardan: faltan SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, "
                    "BOT_AUDIOS_EMAIL o BOT_AUDIOS_PASSWORD")
    transcriptor = TranscriptorElevenLabs(config.elevenlabs_api_key) if config.elevenlabs_api_key else None
    if transcriptor is None:
        log.warning("los audios no se transcriben: falta ELEVENLABS_API_KEY")
    cuentas = None
    if config.supabase_url and config.supabase_clave_secreta:
        cuentas = CuentasSupabase(config.supabase_url, config.supabase_clave_secreta)
    else:
        log.warning("no se pueden crear cuentas desde el panel: faltan SUPABASE_URL o SUPABASE_SECRET_KEY")
    pronostico = None
    if config.weatherapi_key:
        pronostico = WeatherApi(config.weatherapi_key, timedelta(minutes=config.pronostico_minutos))
    else:
        log.warning("no hay pronóstico: falta WEATHERAPI_KEY")
    return crear_app(
        pool=crear_pool(config.database_url),
        canal=CanalWhatsApp(config.whatsapp_token, config.whatsapp_phone_number_id, config.whatsapp_api_version),
        modelo=ModeloClaude(config.anthropic_api_key, modelo=config.modelo),
        secreto_app=config.whatsapp_app_secret,
        verify_token=config.whatsapp_verify_token,
        con_worker=config.worker,
        verificador=VerificadorTokens(config.supabase_url, config.supabase_jwt_secret),
        origenes_panel=config.origenes_panel,
        almacen=almacen,
        almacen_documentos=almacen_documentos,
        transcriptor=transcriptor,
        panel_url=config.panel_url,
        saludar=True,
        cuentas=cuentas,
        bot_telefono=config.bot_telefono,
        version=config.version,
        pronostico=pronostico,
    )

