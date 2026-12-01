# pipeline/ficha — título, descripción y etiquetas de YouTube

```
python -m pipeline.ficha --carpeta salida/<canal>/<video> [--forzar]
```

Claude (Claude Code con la suscripción, esfuerzo low, sin herramientas, respetando la guardia del 60 % de la
ventana) lee `01_guion/guion_verificado.md` y la nota de título de la verificación y propone: título,
descripción, etiquetas, el texto grande de la miniatura (2-4 palabras) y el prompt de la imagen de fondo.
Prompt versionado en `prompt_ficha.md` (+ `prompt_ficha_usuario.md`).

El código lo deja limpio y comprobado, en `06_ficha/`:
- `titulo.txt`: como mucho 100 caracteres, sin emojis ni signos repetidos. Avisa si repite algo que la
  verificación marcó como erróneo (p. ej. «Edad Media»).
- `descripcion.txt`: texto llano, sin emojis, hashtags, viñetas, enlaces ni símbolos decorativos; al final,
  las fuentes de los datos verificados o corregidos (`FICHA_FUENTES_EN_DESCRIPCION=0` para quitarlas).
- `etiquetas.txt`: separadas por comas, sin «#», sin duplicados (tampoco por mayúsculas o acentos), con las
  `etiquetas_fijas` del canal primero y **como mucho 500 caracteres**; las que no caben se quitan y se avisa.
- `ficha_claude.json` (respuesta de Claude), `ficha_meta.json` (huella, avisos, coste orientativo) y `prompt_ficha.md`.

Reutilización: si el guion, la nota de título, la versión del prompt y las reglas del canal no han cambiado, no
se vuelve a llamar a Claude. Si retocas a mano un .txt, nunca se pisa (se avisa); `--forzar` lo rehace todo y
guarda tu versión como `*.editado-<fecha>.txt`.
