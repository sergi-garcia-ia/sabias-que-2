# Historial de cambios importantes
## 2026-11-30
- Estructura inicial del repositorio.
## 2026-12-01
- .env.example con todas las claves y su origen; cargador pipeline/config.py; requirements.txt.
- Sistema de estilos: interfaz común, registro central, cargador y plantilla _plantilla/.
- Entorno técnico: instaladores de un solo comando (instalar.ps1 para Windows, instalar.sh para Linux/macOS) que crean .venv, instalan requirements.txt y crean .env desde .env.example sin sobrescribirlo; comprobador pipeline/comprobar_entorno.py; versiones acotadas en requirements.txt; .gitattributes para los finales de línea; sección «Instalación» en el README.
