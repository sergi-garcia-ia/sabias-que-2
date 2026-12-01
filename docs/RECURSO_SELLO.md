# Recurso visual recurrente: sello de lacre

Regla fija del canal en estilo `stickman`. Se usa **igual en todos los vídeos**: mismo aspecto, misma entrada, misma duración, misma salida, mismo sitio y mismo límite de frecuencia. No se improvisa una variante nueva por vídeo.

El arte y el motor viven en ficheros propios, para no cruzarse con el trabajo sobre la tabla de planos:

| Qué | Dónde |
|---|---|
| Motor (arte, tiempo, overlay, golpe, frecuencia) | `estilos/stickman/motor/sello.py` |
| Activos reutilizables (SVG, PNG, WAV) | `estilos/stickman/biblioteca/sello/` |
| Pruebas | `tests/test_sello.py` |
| Previews de esta decisión | `/workspace/guiones/sello_preview/` |

Se construye **una sola vez con SVG/PIL**, en local. No hay API de pago ni banco de imágenes o de audio.

## 1. Decisión de Sergi (1 dic 2026)

| Pregunta | Decisión |
|---|---|
| ¿Para qué momento? | **Los dos casos**, con una variante cada uno |
| ¿Cómo se ve? | Un **sello de lacre rojo** que se estampa en pantalla |
| ¿Cómo desaparece? | Se desvanece **como tinta que se seca** |
| ¿Cuánto rato se ve? | **2,5 segundos** en total |

## 2. Para qué sirve (y para qué no)

Es el sello del canal, no un adorno ni un énfasis genérico. Las cifras y las frases clave siguen yendo en la cartela de papel.

| Variante | Cuándo se usa | Cuándo no |
|---|---|---|
| `mentira` | Un personaje **dice algo que no es del todo cierto** o **exagera** | Un dato verdadero, una opinión neutra, un simple «no» |
| `giro` | Se **revela un giro** de la historia (lo que el espectador no esperaba) | Un cambio de plano, un dato nuevo que no tuerce lo anterior |

Si hay duda entre sello y cartela, gana la cartela. El sello tiene que seguir siendo raro para que se note.

## 3. Cómo se ve

Plano, 2D, con **una sola sombra dura** desplazada hacia abajo-derecha (sin difuminar) y contorno de tinta cálida `#030202`. Sin degradados, sin brillos, **sin texto** en el sello (vale en cualquier idioma). El emblema es una impresión en el lacre, más oscura, no un dibujo a color.

| | `mentira` | `giro` |
|---|---|---|
| Lacre | Rojo lacado, más vivo `#C42B24` (faceta `#8A1C18`, pozo `#A8241F`) | Carmesí más oscuro `#6E1520` (faceta `#3F0C12`, pozo `#5A111A`) |
| Emblema | **Pluma tachada** (cálamo, barba y un tajo; emblema `#5C1410`) | **Llave** de guardia (ojal, vástago y paletón; emblema `#23080A`) |
| Al estamparse | El lacre **se agrieta un poco** en el golpe (fotograma 3). Las grietas se quedan hasta la salida | Sin grietas |
| Sombra dura | `#1A0C0A`, desplazada 20×22 unidades en el SVG (~12 px a 1080 de alto) | Igual |

El borde es un disco de cera con lóbulos irregulares y una gota abajo, no un círculo perfecto. Alrededor del emblema hay un anillo de tinta. Los dos sellos se generan con el mismo molde; solo cambian el color, el emblema y las grietas.

Activo canónico (el PNG/SVG de la biblioteca): la mentira **ya lleva las grietas** (estado después del golpe). El motor, al animar, usa la versión sin grietas en los 3 primeros fotogramas.

## 4. Entrada, duración y salida (30 fps)

El reloj del sello empieza en `t = 0` cuando aparece. En total está en pantalla **2,5 s = 75 fotogramas** (0 a 74).

| Fase | Tiempo | Qué hace |
|---|---|---|
| Entrada (estampado) | Fotogramas **0–5** (~0,20 s) | Escala **1,40 → 1,18 → 1,00 → 0,94 → 1,03 → 1,00** (cae, pisa con un pequeño sobreimpulso y se queda) |
| Golpe | Fotograma **3** | En mentira aparecen las grietas. Suena un **golpe sintetizado en local** (nada de bancos): 0,22 s, más seco en `mentira` y más grave en `giro` |
| Sacudida de cámara | Fotogramas **3–5** (3 fotogramas) | El cuadro entero se desplaza un poco: `(6, −3)`, `(−5, 4)`, `(3, −2)` px a 1080 de alto |
| Hold | Hasta `t = 1,9 s` | Escala 1,0, quieto, a color lleno |
| Salida | Los **últimos 0,6 s** (fotogramas 57–74) | Se disuelve **como tinta que se seca**: se desatura hacia un marrón mate `#3A2220`, se oscurece un poco y una máscara de ruido se lo va comiendo con un leve sangrado de los agujeros (sin desenfoque gaussiano). El alfa cae del todo al final |

No se interpolan dibujos entre poses: el sello es el mismo PNG, escalado y, en la salida, teñido y recortado.

## 5. Posición y tamaño (fijos)

No se mueve de sitio ni de tamaño de un vídeo a otro, ni de un plano a otro. Así se reconoce de inmediato.

| Parámetro | Valor | En 1920×1080 |
|---|---|---|
| Diámetro del disco (sin la sombra) | **0,22 × alto del cuadro** | 238 px |
| Centro, X | **0,82 × ancho** (tercio derecho, con margen al borde) | 1574 px |
| Centro, Y | **0,68 × alto** (tercio inferior, por encima de los subtítulos) | 734 px |

**No tapa caras ni subtítulos quemados.** Los subtítulos (Alegreya Sans 50 px, como mucho 2 líneas, base a 64 px del borde, contorno de 5 px) reservan la franja inferior; el borde de abajo del sello, sombra incluida, se queda por encima de esa franja (en 1920×1080, la caja termina hacia y ≈ 888 y los subtítulos empiezan hacia y ≈ 901).

Las cartelas van siempre en la franja superior, así que no chocan con el sello.

Si en un plano el tercio inferior derecho cae sobre una cara, **no se pone el sello en ese plano** (se espera al siguiente que lo permita, respetando la frecuencia). El sello **no se desplaza** a otra esquina para esquivarla: el sitio es parte de la firma.

## 6. Frecuencia

Límites duros, los comprueba `validar_frecuencia(planos)`:

1. **Como mucho un sello cada 90 s** (de inicio de uno a inicio del siguiente, en el tiempo del vídeo).
2. **Nunca en dos planos consecutivos.** El sello no cruza un corte: si el plano dura menos de 2,5 s, no se usa en ese plano.
3. Solo los valores `mentira`, `giro` o vacío.

Objetivo blando, para que no se gaste: en un vídeo de 8–12 min, **unas 3–5 veces** (cuando la historia lo pide), no llenando el cupo de 90 s. Si el giro y la mentira caen cerca, se elige el que más cambia la lectura y el otro se deja para más adelante, o se prescinde.

## 7. Cómo se enchufa en la tabla de planos

Añadir **una columna** `sello` a `planos.csv` (o el campo equivalente de cada fila):

```text
sello: mentira|giro
```

Vacío (o `ninguno`) = ese plano no lleva sello. Opcional: `sello_t0` con el retraso en segundos desde el inicio del plano (por defecto 0, para que el estampado caiga al empezar el plano, encima de la frase que lo justifica).

En el montaje, **después** de pegar cartela, etiquetas y subtítulos quemados, en cada fotograma del plano marcado:

```python
from estilos.stickman.motor.sello import superponer, validar_frecuencia

# Antes de producir el vídeo:
avisos += validar_frecuencia(planos)

# En el fotograma (t_local = tiempo dentro del plano, menos sello_t0):
fr = superponer(fr, variante=plano["sello"], t=t_local)
```

Este documento no modifica `motor/tabla.py`, `tipos_plano.yaml` ni el render: el enganche es esa columna y esa llamada, para cuando se pueda tocar el montaje sin conflicto.

El golpe se mezcla en local a `t_entrada + 3/30` s (el fotograma del pisado). El WAV reutilizable está en `biblioteca/sello/golpe_mentira.wav` y `golpe_giro.wav`.

## 8. Qué no hacer

- No poner texto, cifras ni palabras en el lacre.
- No cambiar el color, el emblema, el sitio, el tamaño, la duración ni la disolución «para que encaje mejor» en un vídeo.
- No usar el sello como énfasis de una cartela, ni en un inserto, ni encima de una cara.
- No alargar ni acortar los 2,5 s, ni fundirlo a negro, ni sacarlo con un simple fade de opacidad.
- No descargar el golpe ni el dibujo de un banco; no generar el sello con una API de pago.
- No adoptar un cambio para abaratarlo (otro modelo, menos fotogramas, otro sitio…) sin una prueba A/B del mismo fragmento y la OK de Sergi, como el resto del motor.

