# Decisiones del proyecto
- 2026-11-30: se crea el repositorio con la estructura pipeline/, estilos/, canales/, web/, docs/, salida/.
- 2026-12-01: todas las claves de API se leen solo desde .env en la raíz mediante pipeline/config.py (python-dotenv); .env.example documenta cada clave y dónde conseguirla; .env nunca se sube (.gitignore).
- 2026-12-01: estilos como plugins. Interfaz común en estilos/base.py (entrada: guion, audio, canal, carpeta de salida; salida: vídeo + apoyo). Registro central estilos/registro.yaml; pipeline/estilos.py carga la carpeta por nombre. Añadir estilo = carpeta + línea en el registro, sin tocar el motor.
