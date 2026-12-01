# Proceso de incidencias

Este proceso es un paso fijo más al generar un vídeo, no un arreglo improvisado. Cuando un
vídeo o una fase no sale como se esperaba, **primero se registra y se explica la causa**.
Solo después se corrige. Si es algo que no puede repetirse, se convierte en una
[regla fija](REGLAS_FIJAS.md) con un comprobador automático y un test de regresión.

## Qué cuenta como incidencia

- Un fallo automático del pipeline (el comando termina mal, el paso no queda marcado como hecho).
- Una excepción inesperada.
- Un control de calidad que no se supera.
- Un aviso de Sergi desde el panel (o `python -m pipeline.incidencias informar`): qué se esperaba, qué ha pasado y en qué momento.

Una **pausa por cuota o conexión** no es una incidencia: el vídeo queda en «Pausado por cuota» y se reanuda solo.

## Dónde se guarda

- En la carpeta del vídeo: `<vídeo>/incidencias/<id>.json`.
- Índice global, una línea por alta o cambio: `salida/incidencias.jsonl`.
- Si el fallo no tiene carpeta de vídeo (un proceso suelto), el JSON va a `salida/incidencias/`.

Cada ficha lleva: vídeo o nombre del proceso, fase, qué se esperaba, qué ha pasado, el momento exacto (fase, paso, número de plano o marca de tiempo, hora del log), un extracto del log (con las claves tachadas), el origen, el estado, la causa y la decisión.

## Estados

| Estado | Significado |
|---|---|
| `abierta` | Registrada. Si aún no hay causa, no se puede pasar a arreglo. |
| `en_arreglo` | Equivale al estado «fix»: ya hay causa y se puede corregir. |
| `cerrada` | Terminada. Exige causa y decisión (`puntual` o `regla_fija`). |

**Antes de cualquier corrección** hay que rellenar el campo `causa`. Mientras falte, la incidencia se queda `abierta` y el paso a `en_arreglo` se rechaza.

## Decisión

Tras entender la causa:

- **`puntual`**: no se espera que vuelva a pasar (un corte raro, un dato mal puesto una vez). Se corrige este vídeo y se cierra.
- **`regla_fija`**: no puede repetirse nunca. Se añade a `docs/REGLAS_FIJAS.md` (número, fecha, incidencia de origen, la regla y cómo se exige), al registro `docs/reglas_fijas.json` y a un test de regresión en `tests/test_reglas_generadas.py`. A partir de entonces `pipeline/reglas.py` se ejecuta antes de cada fase y antes de publicar; si el comprobador falla, **el pipeline se niega a seguir**.

## Cómo se engancha al pipeline

- Antes de cada fase (cola del panel y comandos `python -m pipeline.*`): `pipeline.proceso.preparar_fase`, que llama a `reglas.exigir`. Si una regla fija falla, el paso no arranca, se registra la incidencia con la causa ya rellenada (la regla rota) y el comando sale con error.
- Si el paso falla o salta una excepción: `pipeline.proceso.anotar_fallo` crea la incidencia en la carpeta del vídeo.
- Un control de calidad que no se supera: `pipeline.proceso.anotar_calidad`.

## Panel

En http://127.0.0.1:8765 aparece el bloque **Incidencias abiertas** con las que siguen sin cerrar y un formulario para informar (vídeo, fase, qué se esperaba, qué ha pasado, momento). Desde el detalle se escribe la causa, se elige la decisión y, solo entonces, se pasa a arreglo o se cierra.

## Terminal

```text
python -m pipeline.incidencias listar
python -m pipeline.incidencias abiertas
python -m pipeline.incidencias informar --video prueba/2026-12-01_titulo --fase guion \
    --esperado "…" --ocurrido "…" --momento "paso guion, 19:22"
python -m pipeline.incidencias causa inc-… "la causa"
python -m pipeline.incidencias decision inc-… puntual
python -m pipeline.incidencias decision inc-… regla_fija --regla "…" --exigencia "…"
python -m pipeline.incidencias arreglo inc-…
python -m pipeline.incidencias cerrar inc-…
python -m pipeline.reglas --fase guion --carpeta salida/…
python -m pipeline.reglas --listar
```
