# Reglas fijas del sistema

Estas reglas no se tratan como un arreglo puntual: si algo no puede volver a pasar, queda
aquí, con un comprobador automático cuando es barato de exigir, y el pipeline **se niega a
seguir** si el comprobador falla (`pipeline/reglas.py`, antes de cada fase y antes de
publicar).

Una incidencia del proceso de incidencias (ver [INCIDENCIAS.md](INCIDENCIAS.md)) marcada
como `regla_fija` añade una entrada nueva, numerada, con fecha, origen y cómo se exige, más
un test de regresión en `tests/test_reglas_generadas.py`.

Las reglas R-01 a R-09 se sembraron el 1 de diciembre de 2026 a partir de decisiones ya
tomadas (no de una incidencia concreta). R-10 se añadió el mismo día a petición de Sergi.

## R-01. No superar el 60 % de las ventanas de uso de Claude y ChatGPT
- **Fecha:** 2026-12-01
- **Origen:** decisión previa (semilla)
- **Regla:** Nunca se pasa del 60 % de una ventana de uso de Claude ni de ChatGPT. Si la última lectura ya está en el tope y la ventana no se ha reiniciado, no se llama a esos proveedores.
- **Cómo se exige:** `pipeline/reglas.py` → `ventana_uso`, antes de las fases que usan Claude o ChatGPT. Lee `salida/.uso_claude.json` (y `.uso_chatgpt.json` si existe). Claude Code ya tenía la misma guarda en `claude.comprobar_ventana` (`CLAUDE_USO_MAX=0.60`). La ventana de ChatGPT no se puede medir desde aquí salvo que exista esa lectura.

## R-02. Claude y ChatGPT se usan con la suscripción, no con la API de pago
- **Fecha:** 2026-12-01
- **Origen:** decisión previa (semilla)
- **Regla:** Claude se llama por Claude Code con la suscripción de Sergi (`CLAUDE_BACKEND=cli`). ChatGPT se usa por Codex con la suscripción. No se cobra por la API de Anthropic ni de OpenAI. `ANTHROPIC_API_KEY` se quita del entorno de Claude Code.
- **Cómo se exige:** `pipeline/reglas.py` → `suscripcion_no_api`. Si `CLAUDE_BACKEND=api` (o se pide explícitamente la API de OpenAI), la fase no arranca. Además `claude._entorno_cli()` elimina `ANTHROPIC_API_KEY`.

## R-03. Gastar créditos de ai33 requiere el OK de Sergi
- **Fecha:** 2026-12-01
- **Origen:** decisión previa (semilla)
- **Regla:** No se gastan créditos de ai33 (OpenSpeaker) sin el OK explícito de Sergi: `--confirmar` en la terminal o «Aprobar pago» en el panel.
- **Cómo se exige:** `pipeline/reglas.py` → `ok_ai33`, en la fase de voz si el contexto dice que se va a gastar sin `confirmado=True`. El locutor ya se niega a generar sin confirmación.

## R-04. Reutilizar activos de la biblioteca antes de crear otros nuevos (stickman)
- **Fecha:** 2026-12-01
- **Origen:** decisión previa (semilla)
- **Regla:** Antes de crear un escenario, personaje, objeto o diagrama nuevo del estilo stickman, se busca en la biblioteca de vídeos anteriores. Solo se dibuja desde cero lo que de verdad no existe.
- **Cómo se exige:** `pipeline/reglas.py` → `biblioteca_stickman`. Si el contexto pide `crear_activos` sin `revisado_biblioteca`, o si el vídeo tiene un `consulta_biblioteca.json` que dice que no se consultó, la fase no sigue. El motor stickman deja ese informe en `03_montaje/` cuando lo genera.

## R-05. Los cambios para abaratar el motor se adoptan solo tras una A/B aprobada
- **Fecha:** 2026-12-01
- **Origen:** decisión previa (semilla)
- **Regla:** Ningún cambio pensado para abaratar el motor (modelo más barato, menos agentes, etc.) se adopta para los vídeos futuros sin una prueba A/B del mismo fragmento, con las dos hojas de contacto, y el OK de Sergi.
- **Cómo se exige:** `pipeline/reglas.py` → `ab_aprobada`. Si se intenta aplicar un perfil o cambio (`STICKMAN_PERFIL`, `aplicar_ahorro`) que no está en `salida/.ab_aprobados.json` y no es un perfil ya adoptado (`ahorro`, `calidad`), se niega. El método por defecto no cambia hasta el OK de Sergi.
- **Adoptado el 1 dic 2026:** perfil `ahorro` (A/B del verdugo, `docs/ESTILO_STICKMAN.md` §15). El método A queda como `calidad`.

## R-06. Nunca rehacer desde cero tras un corte: reanudar desde el punto de control
- **Fecha:** 2026-12-01
- **Origen:** decisión previa (semilla)
- **Regla:** Si un paso se corta (conexión, cuota, apagón), al relanzar se sigue desde el punto de control. No se empieza el paso desde cero ni se vuelve a pagar lo ya hecho.
- **Cómo se exige:** `pipeline/reglas.py` → `reanudar_checkpoint`. Si el contexto trae `forzar` o `desde_cero` y el vídeo tiene unidades guardadas en `.checkpoints`, se niega. El panel relanza desde el primer paso sin terminar; `checkpoints.py` reanuda dentro del paso.

## R-07. Respetar el máximo de agentes en paralelo
- **Fecha:** 2026-12-01
- **Origen:** decisión previa (semilla)
- **Regla:** No se lanza un agente (Claude, Codex, navegador…) por encima del máximo global configurado en el panel o en `AGENTES_MAX_PARALELO`.
- **Cómo se exige:** `pipeline/reglas.py` → `max_agentes`: si ya hay más ocupados que el máximo, no se sigue. El propio `pipeline/agentes.py` espera un hueco y no deja pasar de ese tope.

## R-08. Los secretos solo viven en .env y nunca se imprimen
- **Fecha:** 2026-12-01
- **Origen:** decisión previa (semilla)
- **Regla:** Las claves (API, tokens, contraseñas) viven solo en el `.env` de la raíz, que no se sube. Nunca se imprimen, no se copian a la carpeta del vídeo ni se guardan en logs o incidencias.
- **Cómo se exige:** `pipeline/reglas.py` → `secretos`: `.gitignore` tiene que ignorar `.env`; no puede haber `.env` ni `auth.json` en la carpeta del vídeo; un log que se revise no puede traer tokens. Las incidencias redactan las claves del extracto del log.

## R-09. Las anomalías de gasto sin revisar bloquean los vídeos nuevos
- **Fecha:** 2026-12-01
- **Origen:** decisión previa (semilla)
- **Regla:** Si hay gastos que no encajan con lo normal y Sergi no los ha revisado, no se empieza ningún vídeo nuevo. Los que ya están en marcha siguen.
- **Cómo se exige:** `pipeline/reglas.py` → `anomalias_gasto`, al empezar un guion (vídeo nuevo). La cola del panel ya se pausa igual (`gastos.sin_revisar`) hasta pulsar «Los he revisado».

## R-10. Antes de aplicar un cambio, analizar el impacto y, si hay riesgo, probarlo aislado
- **Fecha:** 2026-12-01
- **Origen:** petición de Sergi
- **Regla:** Antes de aplicar cualquier mejora o cambio, se dice si afecta a otros canales o estilos que ya funcionan y si hay riesgo de romper algo. Si lo hay, primero se hace una prueba aislada (rama, flag o vídeo de prueba) y solo después se aplica de forma general.
- **Cómo se exige:** Plantilla `docs/cambios/IMPACTO.md`. `pipeline/reglas.py` → `impacto_cambio` (no bloquea un vídeo en producción: solo cuando se declara que se aplica un cambio). `python -m pipeline.reglas --impacto <nota.md>` valida la nota. Si el cambio toca módulos compartidos y se va a aplicar en general, hace falta la nota; si hay riesgo y la prueba aislada sigue pendiente, no se aplica.

