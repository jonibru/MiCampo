# Backend de Mi Campo: API, webhook de WhatsApp y worker del bot en un solo servicio (RNF-21).
# Las claves llegan por variables de entorno; el contenedor no lleva ninguna (.env queda afuera por .dockerignore).
# Portable: corre igual en Render (piloto) y en Fly.io (producción).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    TZ=America/Argentina/Buenos_Aires

WORKDIR /app

# Primero las dependencias, para que un cambio de código no las vuelva a instalar.
COPY pyproject.toml ./
RUN mkdir micampo && touch micampo/__init__.py \
    && pip install . \
    && pip uninstall -y micampo-backend \
    && rm -rf micampo build

COPY micampo ./micampo
RUN pip install --no-deps . && rm -rf build

# Sin privilegios dentro del contenedor.
RUN useradd --create-home --uid 10001 micampo
USER micampo

# Render y Fly.io avisan el puerto en PORT. Un solo proceso: el worker del bot vive adentro del servicio.
ENV PORT=8000
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn --factory micampo.api:crear_app_desde_entorno --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*' --workers 1"]
