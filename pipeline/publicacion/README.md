# pipeline/publicacion — todo lo necesario para subir el vídeo a mano

```
python -m pipeline.publicacion --carpeta salida/<canal>/<video> [--proveedor-miniatura X] [--confirmar] [--forzar]
```

Ejecuta en orden la ficha (título, descripción, etiquetas), la miniatura y los subtítulos. **No sube nada a
YouTube**: deja los archivos en la carpeta del vídeo para revisarlos y subirlos a mano. Cada paso reutiliza lo
que ya esté hecho y siga valiendo, así que relanzarlo no vuelve a gastar. Si un paso falla, los que no dependen
de él siguen, y al final se resume qué falta.

Para subir: `06_ficha/titulo.txt`, `06_ficha/descripcion.txt`, `06_ficha/etiquetas.txt`,
`05_miniatura/miniatura.jpg` y `07_subtitulos/subtitulos.<idioma>.srt`.
