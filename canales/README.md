# Canales

Un archivo `canales/<id>.yaml` por canal. El `<id>` es el nombre del archivo sin `.yaml`
(minúsculas, números y guiones) y es el que se usa en los comandos (`--canal <id>`).
Los archivos que empiezan por `_` se ignoran: `_plantilla.yaml` es la plantilla comentada.

## Crear un canal nuevo

1. Copia `_plantilla.yaml` como `canales/<id>.yaml`.
2. Rellena los campos (ver abajo).
3. Comprueba que es válido:

```bash
# Windows
.venv\Scripts\python -m pipeline.canales
# Linux / macOS
.venv/bin/python -m pipeline.canales
```

## Campos

| Campo | Obligatorio | Qué es |
|---|---|---|
| `nombre` | sí | Nombre visible del canal |
| `idioma` | sí | Código de idioma (`es`, `en`, `ca`…) |
| `nicho` | sí | Temática del canal en una frase |
| `voz.proveedor` | sí | `openspeaker` o `elevenlabs` |
| `voz.id` | sí | Id de la voz en ese proveedor |
| `voz.velocidad` | no (1.0) | Número entre 0.5 y 2.0 |
| `estilo` | sí | Uno de los estilos de `estilos/registro.yaml` |
| `reglas.duracion_objetivo` | no | Texto libre: «60 s», «8-10 min» |
| `reglas.tono` | no | Cómo debe sonar el guion |
| `reglas.palabras_prohibidas` | no ([]) | Lista de palabras que nunca deben salir |
| `reglas.frase_cierre` | no ("") | Frase fija al final de cada vídeo |
| `reglas.subtitulos_quemados` | no (false) | `true` = subtítulos dentro del vídeo |
| `reglas.formato_miniatura` | no (16:9) | `16:9` o `9:16` |
| `reglas.etiquetas_fijas` | no ([]) | Etiquetas que se añaden siempre |
| `reglas.extra` | no ({}) | Cualquier otra regla propia del canal |
| `url_youtube` | no | URL pública del canal; se guarda en los metadatos del vídeo |
| `marca_agua` | no (activa, 30 s, 30 %) | Marca de agua quemada: `activa`, `texto`, `intervalo_s`, `opacidad` (ver `docs/MARCA_AGUA.md`) |

Si falta un campo obligatorio, o el estilo no está registrado, `pipeline/canales.py`
lo dice con un mensaje claro en lugar de fallar más tarde.

## Canales actuales

- `prueba`: canal de pruebas (historias históricas curiosas). El id de voz es
  provisional (Alejandro) hasta que Sergi elija.
- `stickman`: «Todo lo cuenta Stickman» (handle elegido `@sabiasque_stickman`).
  Estilo stickman, vídeos de 8–12 min, subtítulos quemados y música según el tema.
  El canal de YouTube aún no está creado: `url_youtube` va comentada (URL prevista
  `https://www.youtube.com/@sabiasque_stickman`).

## Desde el código

```python
from pipeline.canales import listar_canales, cargar_canal
canal = cargar_canal("prueba")   # dict validado, con las reglas por defecto rellenadas
```
