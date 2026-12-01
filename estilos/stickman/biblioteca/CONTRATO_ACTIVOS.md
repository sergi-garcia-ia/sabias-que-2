# Contrato de los activos SVG del estilo «stickman avanzado»

Fuente de verdad del dibujo: la skill `stickman-avanzado` (`~/.claude/skills/stickman-avanzado/SKILL.md` y `references/`).
Este contrato solo fija **cómo** se entregan los SVG para que el motor (`estilos/stickman/motor/`) los componga solos.

## Reglas comunes (todas las piezas)
- SVG 1.1 válido, escrito a mano forma a forma. Prohibido: `<linearGradient>`, `<radialGradient>`, `<filter>`, `opacity`/`fill-opacity` para sombrear, `<image>`, `<text>` (los textos los pone el motor), `<style>` con CSS, `<use>` que apunte a otros archivos.
- Tinta `#030202`, relleno plano + una sola sombra dura por material, `stroke-linejoin="round"`, `stroke-linecap="round"`.
- Colores HEX de la paleta de la skill (SKILL.md §1 «Paleta HEX»), apagados; el protagonista es lo más saturado.
- Sin sangre, heridas ni cadáveres.
- Se renderizan con **resvg** (`.venv/bin/python -c "import resvg_py"`): usa solo SVG estático simple (path, rect, circle, ellipse, polygon, polyline, line, g, clipPath, defs, symbol + use interno).

## Personajes (`biblioteca/personajes/<id>.svg`)
- `viewBox="0 0 800 1000"`, **sin rectángulo de fondo** (transparente).
- Adulto: pies (suela) en **y = 915**, coronilla en y ≈ 60 → 855 u = 4,5 cabezas. Niño: 3 cabezas, suela en y = 915.
- Centro del cuerpo en **x = 400**. Mira hacia la **derecha del espectador** (tres cuartos) salvo que se pida otra cosa; el motor lo voltea si hace falta.
- Contorno exterior 5 u, interior 2,5 u (a esa escala el personaje principal a ~75 % del alto de 1080 sale a ~5 px).
- Cara: cabeza `#FCFCFC` con media luna `#D7D6D4` (variante Golden History), ojos de punto sin brillo, nariz «c», boca de una línea.
- **Expresiones intercambiables:** dentro de la cabeza, un `<g id="cara_<emocion>">` por expresión (solo ojos, cejas, nariz y boca). Todas se dibujan en el archivo; el motor deja visible solo una. Nombres permitidos: `neutro`, `serio` (enfadado/decidido), `triste`, `sorprendido`, `contento`, `desprecio` (cejas en V + boca torcida hacia abajo), `miedo`, `ordenando` (grito con dientes).
- Primera línea del archivo tras `<svg ...>`: un comentario `<!-- personaje: <id> · pose: ... · caras: a,b,c -->`.

## Escenarios (`biblioteca/escenarios/<id>.svg`)
- 1080 de alto; ancho 1920 × k (panorámica para paneos). Fondo opaco (cielo incluido).
- Capas `<g id="fondo">` (trazo 2, colores mezclados 30–50 % hacia el gris del cielo), `<g id="medio">` (trazo 4), `<g id="primer_plano">` (trazo 5).
- **Zona de actores:** franja del suelo entre y = 860 y y = 1060 libre de objetos altos en las zonas indicadas en el encargo, para que el motor ponga personajes encima.
- Sin personajes principales dibujados (se añaden por el motor). Gente diminuta de fondo permitida (≈3 % del alto).
- Primera línea tras `<svg>`: comentario `<!-- escenario: <id> · zonas_libres_x: a-b, c-d · suelo_y: N -->`.

## Diagramas y mapas (`biblioteca/diagramas/<id>.svg`)
- `viewBox="0 0 1920 1080"`, papel de infografía `#F0E7CE`, rojo `#B7322B`, oliva `#545B35`, dorado `#E6C066`, tinta `#030202`.
- Sin texto: los rótulos los pone el motor. Cada punto a rotular lleva `id` y coordenadas exactas (p. ej. `<circle id="punto_nuremberg" cx=".." cy=".."/>`).
