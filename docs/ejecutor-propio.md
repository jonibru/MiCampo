# Usar una compu propia para las pruebas (GitHub Actions self-hosted)

Está preparado pero **apagado**: sin la variable `CI_RUNNER` todo corre en GitHub. Sirve cuando el repo sea privado y
se quiera dejar de gastar minutos.

## Antes: riesgos

- **Nunca registrar la compu con el repo público.** El workflow no manda forks ni repos públicos a la compu, pero un
  fork puede cambiar el workflow en su propio pull request. Lo que de verdad lo frena es el filtro del paso 4, que
  vive en la compu.
- **Lo que corre ahí es código del repo y de sus dependencias** (pip, npm) con acceso a Docker. Alguien con permiso de
  escritura, o un paquete comprometido, puede llegar a los archivos y a la red de la casa.
- **WSL no es una caja fuerte.** Apagar el acceso a `C:` evita accidentes, no a un atacante. Si la compu tiene cosas
  delicadas, conviene otra máquina.
- **Con la compu apagada las pruebas quedan en espera** (GitHub las da por fallidas a las 24 h). Para volver a GitHub
  se borra la variable.
- Una corrida cancelada puede dejar contenedores de Postgres prendidos: `docker ps` y `docker rm -f <id>`.
- GitHub anunció y postergó un cobro por minuto para ejecutores propios: mirar los precios vigentes antes de activar.

## Windows 11: usar WSL

Sí conviene. Los pasos del workflow son de Linux y los tests usan contenedores Linux; un ejecutor instalado en Windows
pediría cambiar el workflow.

## Pasos

1. En PowerShell, una distro solo para esto: `wsl --install -d Ubuntu-24.04`.
2. Adentro, en `/etc/wsl.conf`, sacarle el acceso a Windows, y después `wsl --terminate Ubuntu-24.04`:

   ```ini
   [automount]
   enabled=false
   [interop]
   enabled=false
   appendWindowsPath=false
   ```

3. En Docker Desktop: Settings → Resources → WSL integration → activar `Ubuntu-24.04`. Comprobar con `docker run --rm
   hello-world`. Instalar `git` y `python3`, y crear la carpeta que usa `setup-python`:
   `sudo mkdir -p /opt/hostedtoolcache && sudo chown $USER /opt/hostedtoolcache`.
4. Con el repo ya privado: Settings → Actions → Runners → New self-hosted runner → Linux x64. Seguir los comandos que
   muestra GitHub y, en `config.sh`, agregar la etiqueta `micampo-pc`. Antes de prenderlo, copiar
   `backend/herramientas/filtro_runner.py` a la carpeta de usuario (fuera del repo; como `C:` no está montado, pegarlo
   con un editor) y en la carpeta del runner:

   ```bash
   printf '#!/bin/sh\nexec python3 -I "$HOME/filtro_runner.py"\n' > "$HOME/filtro.sh" && chmod +x "$HOME/filtro.sh"
   echo "ACTIONS_RUNNER_HOOK_JOB_STARTED=$HOME/filtro.sh" >> .env
   echo "AGENT_TOOLSDIRECTORY=/opt/hostedtoolcache" >> .env
   ```

5. Prenderlo con `./run.sh` y dejar la ventana abierta mientras se trabaja (al cerrarla, se apaga).
6. En GitHub: Settings → Secrets and variables → Actions → Variables → `CI_RUNNER` = `micampo-pc`.
7. Probar con "Run workflow" en **Pruebas** y revisar en el log que el filtro pasó.

Para apagarlo: borrar la variable `CI_RUNNER`. Si el repo vuelve a ser público, además quitar el runner en
Settings → Actions → Runners.

Respaldo, tipo de cambio, publicación del backend y la caché de la imagen siguen en GitHub.
