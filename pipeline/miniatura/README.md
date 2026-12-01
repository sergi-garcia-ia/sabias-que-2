# pipeline/miniatura — miniatura del vídeo

```
python -m pipeline.miniatura --carpeta salida/<canal>/<video>                         # proveedor del canal o local (gratis)
python -m pipeline.miniatura --carpeta … --proveedor openspeaker --estimar            # qué costaría, sin gastar
python -m pipeline.miniatura --carpeta … --proveedor openspeaker --confirmar          # genera (gasta)
```

Necesita la ficha (`06_ficha/ficha_meta.json`), que trae el texto grande (hook de 2-4 palabras, no el título),
la palabra destacada y el prompt de la imagen. Resultado en `05_miniatura/`:
- `fondo.png`: la imagen sin texto, del proveedor elegido.
- `miniatura.jpg`: la que se sube. Tamaño según `reglas.formato_miniatura` (16:9 -> 1280x720; 9:16 -> 720x1280),
  JPG de menos de 2 MB. Degradado oscuro en el lado del texto, hook en mayúsculas con fuente condensada gruesa,
  blanco con la palabra destacada en amarillo, contorno negro y sombra.
- `miniatura.json`: proveedor, coste, prompt, hook y huellas.

## Proveedores (enchufables, `proveedores.py`)
| nombre | qué es | coste | qué hace falta |
|---|---|---|---|
| `local` | fondo dramático generado en el ordenador (sin IA) | gratis | nada (por defecto) |
| `openspeaker` | Imagen 3 vía ai33/OpenSpeaker | 550 créditos por imagen (1K) | `OPENSPEAKER_API_KEY` (la de la voz) |
| `gemini` | Nano Banana (`gemini-2.5-flash-image`) | ~0,04 USD por imagen | `GEMINI_API_KEY` de AI Studio, con facturación |
| `fal` | FLUX schnell | ~0,003 USD por imagen | `FAL_KEY` |
| `grok` | Grok Imagine de xAI (`grok-imagine-image-2.0`, 1K) | ~0,04 USD por imagen | `XAI_API_KEY` |
| `manual` / `nanobanana_flow` | fondos hechos fuera (p. ej. Nano Banana Lite en Flow, navegador) e importados de una carpeta como `fondo_XX.png` | 0 | `MINIATURA_MANUAL_DIR` (si no, `variantes_<…>/importar/`) |
| `grok_imagine_web` | Grok Imagine en la web/app de Grok, importado a mano (`prompts_grok.md` + `importar/`) | 0 (suscripción) | nada |
| `chatgpt` | la herramienta de imágenes de ChatGPT, mediante el CLI de Codex (`codex exec`) | 0 extra: suscripción de ChatGPT (cuenta en sus límites) | `codex` instalado y `codex login` hecho una vez |

`chatgpt` no necesita `--confirmar` (no cobra aparte), tarda unos 2 minutos por imagen y, si salta el límite de uso
de la suscripción, se para sin reintentar. Usa la sesión de Codex que haya en `CODEX_HOME` (en la caja,
`/home/box/.codex-cuentas/cuenta1`); sin sesión avisa.

## 10 variantes por IA, siempre (paso por defecto)
`python -m pipeline.miniatura --carpeta …` (y `pipeline.publicacion`) hace la miniatura principal y, además,
`reglas.miniatura_variantes` (10 por defecto) variantes con cada IA de `reglas.miniatura_proveedores`
(por defecto `[grok_imagine_web, chatgpt, nanobanana_flow]`), para que Sergi elija:
- **Lluvia de ideas:** una sola llamada a Claude propone 10 × N ideas, todas de estilos distintos (ninguno repetido
  entre IAs ni con ideas ya guardadas), repartidas según lo que mejor hace cada IA. Numeración seguida: la 1.ª IA
  1-10, la 2.ª 11-20… Resumen en `05_miniatura/lluvia_ideas.md`.
- **grok_imagine_web** y **nanobanana_flow** (web, incluidas en las suscripciones): escriben `prompts_grok.md` /
  `prompts_nanobanana.md` en su carpeta y esperan los fondos en `importar/fondo_XX.png`. Mientras faltan, la
  variante queda «por importar» (no es un error); al relanzar, el código pone los ganchos. No piden `--confirmar`.
- **chatgpt:** gratis con la suscripción, por tandas de 2-3; si salta el límite, para y sigue la próxima vez.
- **grok** (API de pago) sigue disponible como alternativa y pide `--confirmar`. Si una IA no puede (falta
  `--confirmar`, límite, error), las demás siguen.
- Una hoja de contactos por IA (`variantes_<ia>/hoja_contactos.jpg`). Reutilización por idea: nada se rehace ni se
  vuelve a pagar si su fondo y su prompt no han cambiado; un fondo anterior solo se aparta cuando el nuevo ha salido bien.

Opciones: `--variantes N`, `--proveedores a,b,c`, `--sin-variantes` (solo la principal), `--solo-variantes`,
`--estimar`. Con `--variantes N --proveedor P` se hacen solo las de esa IA.

## Detalle de las variantes
Genera N miniaturas alternativas en `05_miniatura/variantes_<proveedor>/` sin tocar la principal:
`fondo_XX.png`, `miniatura_XX.jpg`, `hoja_contactos.jpg` (todas numeradas) y `variantes.json` (prompts, coste, huellas).
Las ideas están en `conceptos.json` de esa carpeta (`concepto`, `hook`, `destacada`, `color`, `prompt`, `id` opcional
para numerar): se pueden escribir a mano y, si no hay, las propone Claude en una llamada. Cada proveedor tiene su
carpeta y sus ideas, para comparar IAs con estilos distintos. Un fondo intacto con el mismo prompt no se vuelve a
pagar; si se cambia el prompt de una idea, solo se rehace esa. Con `chatgpt` se piden 2-3 por llamada
(`CHATGPT_LOTE`) y, si salta el límite, lo hecho queda guardado y la siguiente vez sigue por donde iba.

Se elige con `--proveedor`, con `reglas.miniatura_proveedor` del canal o con `MINIATURA_PROVEEDOR` en `.env`.
El plan Google AI Plus (app Gemini) no da clave de API: para `gemini` hace falta crear la clave en AI Studio.
Para añadir otro proveedor: una clase con `nombre`, `de_pago`, `coste_estimado` y `generar(prompt, destino, aspecto)`
y una línea en `PROVEEDORES`.

## Reutilización
El fondo de pago no se vuelve a pedir si `fondo.png` está intacto (sha256) y se hizo con el mismo prompt,
proveedor y formato. Si solo cambia el texto, se recompone gratis con el mismo fondo. Los de pago necesitan
`--confirmar` solo cuando de verdad hay que generar; `--forzar` lo rehace y guarda lo anterior como `*.anterior-<fecha>`.
