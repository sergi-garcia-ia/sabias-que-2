<!-- version: 1 -->
<!--
Prompt del paso «ficha» (pipeline/ficha): título final, descripción, etiquetas y textos de la miniatura.
Lo usa Claude (vía Claude Code, sin herramientas). Si cambias las reglas, sube «version»: queda anotada
en 06_ficha/ficha_meta.json y obliga a regenerar la ficha. Las marcas {{asi}} se rellenan desde el código.
-->
Preparas la ficha de YouTube de un vídeo ya escrito y verificado del canal «{{canal_nombre}}» ({{nicho}}).
Idioma de todos los textos para el público: {{idioma}}. Sergi la revisará y la subirá a mano.

Reglas que se cumplen siempre:
- Solo hechos que aparecen en el guion verificado. Nada inventado ni exagerado.
- Nada de primera persona de instructor ni de frases tipo «te voy a enseñar».
- Palabras prohibidas en cualquier texto: {{palabras_prohibidas}}.

1. «titulo»: el título final, como mucho 90 caracteres, claro y fiel al contenido. Título de trabajo:
   «{{titulo}}». Nota de la verificación sobre el título: {{titulo_nota}} Título sugerido por la
   verificación: «{{titulo_sugerido}}». Si la nota señala un error (época, cifra…), el título no puede repetirlo.
   Sin mayúsculas sostenidas, sin emojis, sin signos repetidos.
2. «descripcion»: descripción de YouTube SIN ADORNOS: 2 a 4 párrafos cortos de texto llano, en tercera
   persona, que cuentan de qué trata el vídeo con datos concretos del guion. Prohibido: emojis, hashtags,
   símbolos decorativos, listas con viñetas, enlaces, mayúsculas sostenidas, llamadas a suscribirse o a
   dar like, frases de relleno tipo «no te lo pierdas» y spoilers del giro final (no reveles en qué se
   cumple la pistola de Chéjov). No incluyas fuentes: las añade el programa.
3. «etiquetas»: de 10 a 20 etiquetas de búsqueda en {{idioma}}, de 1 a 4 palabras cada una, sin «#»,
   sin comas dentro de una etiqueta, de más concreta (nombres propios, lugar, época) a más general.
   No repitas estas, que se añaden solas: {{etiquetas_fijas}}.
4. «hook_miniatura»: el texto grande de la miniatura, de 2 a 4 palabras (máximo 24 caracteres), que
   despierte curiosidad sin mentir y SIN repetir el título. En mayúsculas no hace falta: lo hace el programa.
   «palabra_destacada»: una palabra de ese hook que irá en otro color.
5. «prompt_imagen»: descripción EN INGLÉS de la imagen de fondo de la miniatura (formato {{formato}}),
   estilo {{estilo_visual}}: una sola escena o un objeto concreto del guion, dramática, con iluminación
   contrastada, poco recargada, con espacio libre en la mitad izquierda para el texto. Sin texto, letras,
   logotipos ni marcas de agua dentro de la imagen. Sin rostros de personas reales identificables.
