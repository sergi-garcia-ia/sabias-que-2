# Marca de agua y metadatos del vídeo

En cada vídeo final la marca con el nombre del canal va **quemada en los píxeles**,
en la misma pasada de ffmpeg que los subtítulos quemados (si se queman en este
paso), no en una pista de superposición que se pueda quitar recortando el
archivo. El nombre del canal también queda en los **metadatos** del contenedor.

El paso compartido es `pipeline/exportacion.py` (`python -m pipeline.exportacion`).
Escribe `04_video/video_final.mp4` a partir del montaje de `03_montaje/`. Los
estilos (stickman u otros) no hace falta que implementen la marca por su cuenta.

## Cómo se ve

- Texto: el `nombre` del canal, o `marca_agua.texto` si se indica.
- Tamaño: un 2,5 % de la altura del fotograma (~27 px a 1080p).
- Opacidad: 30 % por defecto (rango recomendado 25–35 %).
- Fuente: Cinzel (la del estilo stickman) si está en el repo; si no, una serif
  del sistema. Se puede fijar otra con `marca_agua.fuente`.
- Color: crema `#F5F2E6` con un trazo fino de tinta, para que se lea tanto
  sobre papel claro como sobre una escena de noche.

## Cómo se mueve

Cada 20–40 segundos (30 s de base, con una desviación pequeña y **determinista**
según una semilla del vídeo: canal + título + archivo) la marca cambia de
esquina, con un fundido de 0,5 s. El ciclo no se inventa al azar en cada
exportación: la misma semilla produce el mismo programa de posiciones.

Posiciones que usa, y las que evita:

- Usa: arriba a la izquierda, arriba a la derecha, a media altura a la
  izquierda, a la derecha pero en la mitad alta, abajo a la izquierda (por
  encima de la franja de subtítulos).
- Evita: el centro inferior (subtítulos) y el tercio inferior derecho (sitio
  del sello de lacre del canal stickman).

## Metadatos del archivo

ffmpeg escribe, en el contenedor:

| Campo       | Valor                                      |
|-------------|--------------------------------------------|
| `title`     | Título del vídeo (o el nombre del canal)   |
| `artist`    | Nombre del canal                           |
| `copyright` | `© <nombre del canal>`                     |
| `comment`   | Nombre del canal, y la URL de YouTube si está en `url_youtube` |

## Configuración por canal

En `canales/<id>.yaml`:

```yaml
url_youtube: "https://www.youtube.com/@SabiasQueIngenio"   # opcional

marca_agua:
  activa: true          # false desactiva la marca pintada; los metadatos se siguen escribiendo
  texto: ""             # vacío = se usa «nombre»
  intervalo_s: 30
  opacidad: 0.30
  # fundido_s: 0.5
  # tamano_rel: 0.025
  # nombre_confirmado: true
  # fuente: ""
```

Si se omite el bloque, se aplican esos valores por defecto: la marca sale en
todos los canales salvo que se ponga `activa: false`.

### Nombre aún no confirmado

Si el canal usa el estilo stickman y no se ha marcado `nombre_confirmado: true`,
o si se pone `nombre_confirmado: false`, el exportado usa igual el `nombre`
configurado y deja un aviso en el informe (`04_video/exportacion.json`).

El canal stickman está en `canales/stickman.yaml`: nombre «Todo lo cuenta Stickman»,
handle elegido `@sabiasque_stickman`, con `marca_agua.nombre_confirmado: true`.
El canal de YouTube aún no está creado, así que `url_youtube` va comentada
(URL prevista `https://www.youtube.com/@sabiasque_stickman`).

El canal de curiosidades, cuando exista en `canales/`, es «¿Sabías que…? Ingenio»
(`@SabiasQueIngenio`). El canal de pruebas sigue en `canales/prueba.yaml`
(«Historias de otro tiempo (prueba)»).

## Comandos

```bash
# Encode suelto (p. ej. una demo)
.venv/bin/python -m pipeline.exportacion \
  --entrada ruta/al/montaje.mp4 --salida ruta/final.mp4 --canal prueba \
  --titulo "Título del vídeo"

# Paso del pipeline: lee 03_montaje/ y escribe 04_video/video_final.mp4
.venv/bin/python -m pipeline.exportacion --carpeta salida/<canal>/<video>
```

`--srt archivo.srt` quema los subtítulos **en la misma pasada** que la marca.
No lo uses si el estilo (p. ej. stickman) ya los ha pintado en el montaje: se
verían dos veces.

## Pruebas

`python -m unittest tests.test_marca_agua -v` comprueba el grafo de filtros, el
programa de posiciones (determinista, sin zonas prohibidas) y los argumentos
de metadatos, sin llamar a APIs de pago.
