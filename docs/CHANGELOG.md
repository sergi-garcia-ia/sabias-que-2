# Historial de cambios importantes
## 2026-11-30
- Estructura inicial del repositorio.
## 2026-12-01
- .env.example con todas las claves y su origen; cargador pipeline/config.py; requirements.txt.
- Sistema de estilos: interfaz común, registro central, cargador y plantilla _plantilla/.
- Entorno técnico: instaladores de un solo comando (instalar.ps1 para Windows, instalar.sh para Linux/macOS) que crean .venv, instalan requirements.txt y crean .env desde .env.example sin sobrescribirlo; comprobador pipeline/comprobar_entorno.py; versiones acotadas en requirements.txt; .gitattributes para los finales de línea; sección «Instalación» en el README.
- Multicanal: configuración por canal en canales/<id>.yaml (nombre, idioma, nicho, voz, estilo, reglas) con plantilla comentada canales/_plantilla.yaml (sustituye a ejemplo.yaml) y canal de prueba canales/prueba.yaml; cargador y validador pipeline/canales.py (`python -m pipeline.canales`).
- Carpeta por vídeo en salida/<canal>/<fecha>_<titulo-corto>/ con subcarpetas 01_guion … 07_subtitulos y estado.json; pipeline/video.py (crear_carpeta_video, marcar_paso) y comando `python -m pipeline.nuevo_video`. READMEs de canales/ y salida/.
