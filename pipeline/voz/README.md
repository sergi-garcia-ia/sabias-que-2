# pipeline/voz — locución con OpenSpeaker (ai33)

Convierte el guion verificado de un vídeo en audio, lo revisa automáticamente y solo lo da por bueno si pasa el control.

```
python -m pipeline.voz --carpeta salida/<canal>/<fecha>_<titulo> --estimar     # caracteres, duración y créditos (no gasta)
python -m pipeline.voz --carpeta salida/<canal>/<fecha>_<titulo>               # reutiliza la locución si es válida (0 créditos)
python -m pipeline.voz --carpeta salida/<canal>/<fecha>_<titulo> --confirmar   # genera si hace falta (gasta créditos)
python -m pipeline.voz --carpeta salida/<canal>/<fecha>_<titulo> --confirmar --forzar   # rehace a propósito
python -m pipeline.voz --voces --idioma es --acento peninsular --genero male   # buscar voces (no gasta)
```

## Voz por canal
En `canales/<id>.yaml`, bloque `voz`: `proveedor: openspeaker`, `id` (voice_id de OpenSpeaker, p. ej.
`elevenlabs_w5dVoIaN7PmYJH3s3f2r`), `modelo` (por defecto `eleven_multilingual_v2`), `velocidad` (0.5–1.5),
`transcripcion` (true: pide la transcripción para detectar cortes) y, opcional, `palabras_por_minuto` (ritmo real de la voz).
La voz se lee de la configuración **actual** del canal, así que cambiarla vale también para vídeos ya creados.

## Reutilizar: nunca pagar la voz dos veces
Antes de llamar a OpenSpeaker se mira si `02_audio/locucion.mp3` ya vale. Se reutiliza (mensaje
«Reutilizando locución válida (0 créditos)», sin necesidad de `--confirmar`) solo si:
- `locucion.json` dice que pasó el control de calidad;
- el mp3 existe y su tamaño y su sha256 coinciden con los guardados (`huella` en `locucion.json`);
- el texto que se diría hoy (guion limpio) es el mismo (sha256 del texto, sin contar espacios ni markdown);
- la voz, el modelo y la velocidad del canal son los mismos.

Si algo no cuadra, dice por qué hay que generarla («el texto ha cambiado…», «ha cambiado la voz…», «no coincide con
su huella sha256…», «la última locución no pasó el control…») y sigue haciendo falta `--confirmar` para gastar.
Al reutilizar, `estado.json` marca el paso `audio` con `reutilizada: true`, la fecha y cuándo se generó, y
`locucion.json` apunta la fecha en `reutilizaciones`. `--forzar` (con `--confirmar`) la rehace a propósito y guarda
la anterior como `locucion.anterior-<fecha>.mp3/.json`. Las locuciones generadas antes de existir la huella se
aceptan si pasaron el control y el mp3 dura lo que se apuntó: se les calcula la huella (`rellenada: true`).

## Qué hace
1. Lee `01_guion/guion_verificado.md` (si no existe, `guion.md` con aviso «SIN verificar»), quita markdown y acotaciones.
2. Lo envía a OpenSpeaker (`POST /v3/text-to-speech`), espera la tarea y descarga el mp3 (y la transcripción).
   Textos largos (más de `VOZ_MAX_CARACTERES`, 20.000 por defecto) se trocean por párrafos/frases y se unen con ffmpeg.
3. Control de calidad (`calidad.py`):
   - silencio al principio > `VOZ_SILENCIO_INICIO_MAX` (1 s) o al final > `VOZ_SILENCIO_FINAL_MAX` (1,5 s);
   - pausas internas > `VOZ_PAUSA_INTERNA_MAX` (2,5 s): hueco o corte a mitad de frase;
   - transcripción que cubre menos del `VOZ_COBERTURA_MIN` (90 %) del texto o que no termina con las últimas palabras;
   - duración fuera de ±`VOZ_TOLERANCIA_DURACION` (20 %) respecto a palabras / palabras_por_minuto (150 por defecto);
     también por trozo, para cazar un trozo cortado.
4. Si falla: se regenera **una vez** automáticamente. Si vuelve a fallar se **para**: el paso `audio` queda en
   `estado.json` con `error: true` y los motivos, y se avisa por pantalla y por WhatsApp (CallMeBot, si
   `CALLMEBOT_PHONE` y `CALLMEBOT_API_KEY` están en `.env`). Nunca se sigue con un audio defectuoso.
5. Créditos: se consulta `GET /v1/credits` (gratis) antes y después de cada intento y se apunta lo gastado.

## Archivos en 02_audio/
- `locucion.mp3`: la locución aceptada.
- `locucion.json`: voz, modelo, caracteres, créditos antes/después de cada intento, medidas y fallos del control, `huella` (sha256 del mp3 y de lo que se usó para generarlo) y `reutilizaciones`.
- `transcripcion.json`: texto oído y palabras con sus tiempos (servirá para los subtítulos).
- `texto_locucion.txt`: el texto exacto que se envió.
- `locucion.fallido-N.mp3`: intentos rechazados, para escucharlos. Si se repite el paso, lo anterior se renombra a `*.anterior-<fecha>`.

## Coste
Medido el 2026-12-01 con `eleven_multilingual_v2`: ~1,29 créditos por carácter con transcripción
(4.253 caracteres = 5.477 créditos, unos 4,7 minutos de audio). Un vídeo de 5 minutos cuesta unos 5.500 créditos por intento.
