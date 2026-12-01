# panel

Panel web local: `python -m panel` → http://127.0.0.1:8765 (solo este ordenador; `--puerto N`, `--no-abrir`).

- `cola.py`: canales, vídeos de `salida/` y su etapa (guion, verificación, voz, montaje, miniatura/ficha, listo).
- `trabajos.py`: cola de trabajos. Máximo en paralelo (PANEL_MAX_PARALELO o desde el panel). Pasos en orden:
  guion → verificación → voz (de pago) → publicación (ficha, miniatura, subtítulos); el montaje aún no existe.
  Un paso hecho nunca se repite; sin «aprobar pasos de pago» se para antes de la voz. Estado en `estado.json`,
  clave `panel`; salida de cada comando en `<vídeo>/panel.log`.
- `servidor.py`: HTTP con la biblioteca estándar. Rutas: `/`, `/cola` (filas, para el refresco), `/api/cola` (JSON),
  POST `/nuevo`, `/accion` (lanzar/aprobar), `/ajustes`.

## Siempre en marcha en Windows (autoarranque)

```powershell
powershell -ExecutionPolicy Bypass -File panel\instalar_autoarranque.ps1      # una vez (o instalar.ps1 -Autoarranque)
powershell -ExecutionPolicy Bypass -File panel\desinstalar_autoarranque.ps1   # para quitarlo
```
Crea la tarea programada «Panel Sabias Que» de tu usuario (sin administrador): al iniciar sesión lanza
`.venv\Scripts\pythonw.exe -m panel --no-abrir` desde la carpeta del proyecto, sin ventana. Se relanza si se cae
(reintento cada minuto y, además, la tarea se repite cada minuto; si el panel ya está en marcha la copia nueva no
arranca o sale sola con código 0). Reejecutarlo es seguro: reemplaza la tarea y reinicia el panel. `instalar.ps1`
pregunta si lo quieres (o `-Autoarranque` / `-SinAutoarranque`). Favorito: http://127.0.0.1:8765

- Sin consola, la salida va a `salida\panel.log` (rota a `.1` al pasar de 5 MB); `--log archivo` para elegir otro.
- El panel guarda su PID en `salida\panel.pid` (lo usa el desinstalador para cerrarlo).
- Si el puerto lo tiene otro programa, el panel sale con error y lo escribe en el log. En Windows el puerto se abre
  en exclusiva (SO_EXCLUSIVEADDRUSE), así nunca hay dos paneles a la vez.

## Costes y gasto

- Columna «Coste» de la cola: total de cada vídeo; al pulsarlo, el desglose por fase (`/costes?video=…`).
- Bloque «Gasto»: «Gasto 7 días» y «Gasto 30 días» lado a lado, por canal y fase (`pipeline/gastos.py`).
- Si hay gastos que no encajan con lo normal, salen arriba con el motivo y la cola no empieza vídeos nuevos hasta
  pulsar «Los he revisado» (o `python -m pipeline.gastos --revisado`). Lo que ya está en marcha sigue.
