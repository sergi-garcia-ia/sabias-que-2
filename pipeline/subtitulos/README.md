# pipeline/subtitulos — subtítulos .srt y .vtt

```
python -m pipeline.subtitulos --carpeta salida/<canal>/<video> [--forzar]
```

Gratis: no llama a nadie. Usa los tiempos por palabra de `02_audio/transcripcion.json` (llegan con la locución
cuando el canal tiene `voz.transcripcion: true`) y el texto exacto locutado (`02_audio/texto_locucion.txt`), así
que la ortografía, la puntuación y las cifras salen del guion, no de la transcripción automática («1578», no
«mil quinientos setenta y ocho»).

Normas: como mucho 2 líneas de 42 caracteres, de 1 a 7 segundos por bloque, cortes preferentemente al final de
frase o en una coma, sin solapes. Deja en `07_subtitulos/` `subtitulos.<idioma>.srt`, `subtitulos.<idioma>.vtt`
y `subtitulos.json` (bloques, % de palabras emparejadas con el audio, avisos). Si no hay transcripción, lo dice.
Si retocas el .srt a mano, no se pisa (salvo `--forzar`, que guarda tu versión como `*.editado-<fecha>`).
