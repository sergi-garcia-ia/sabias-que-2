"""Bloque de incidencias del panel: lista de abiertas, formulario para informar y ficha de detalle."""
from __future__ import annotations

import html
from urllib.parse import quote

from panel import cola
from pipeline import incidencias

e = html.escape


def _opciones_videos() -> str:
    vids = cola.videos()
    if not vids:
        return '<option value="">(todavía no hay vídeos)</option>'
    partes = ['<option value="">(ninguno / proceso suelto)</option>']
    for v in vids:
        vid = cola.id_video(v["carpeta"])
        partes.append(f'<option value="{e(vid)}">{e(v["canal"])} · {e(v["titulo"])}</option>')
    return "".join(partes)


def _opciones_fases(actual: str | None = None) -> str:
    partes = []
    for f in incidencias.FASES:
        sel = " selected" if f == actual else ""
        partes.append(f'<option value="{e(f)}"{sel}>{e(f)}</option>')
    return "".join(partes)


def _resumen_momento(inc: dict) -> str:
    mom = inc.get("momento") or {}
    bits = []
    if mom.get("texto"):
        bits.append(mom["texto"])
    if mom.get("paso"):
        bits.append(f"paso {mom['paso']}")
    if mom.get("plano") is not None:
        bits.append(f"plano {mom['plano']}")
    if mom.get("marca_tiempo"):
        bits.append(f"t={mom['marca_tiempo']}")
    if mom.get("hora_log"):
        bits.append(str(mom["hora_log"]).replace("T", " ")[:16])
    return " · ".join(bits) or "—"


def seccion() -> str:
    """Bloque para la página principal: abiertas + formulario de aviso."""
    try:
        abiertas = incidencias.abiertas()
    except Exception as ex:  # noqa: BLE001
        return f'<div class="aviso mal">No se pudieron leer las incidencias: {e(str(ex))}</div>'

    aviso = ""
    if abiertas:
        filas = []
        for inc in abiertas:
            falta = "" if inc.get("causa") else ' <span class="chip espera">falta la causa: no se puede arreglar aún</span>'
            filas.append(
                f'<tr><td><a href="/incidencias?id={quote(inc["id"])}"><code>{e(inc["id"])}</code></a></td>'
                f'<td>{e(inc.get("video") or "—")}<br><span class="tenue">{e(inc.get("titulo") or "")}</span></td>'
                f'<td>{e(inc.get("fase") or "—")}</td>'
                f'<td>{e(inc.get("esperado") or "")}</td>'
                f'<td>{e(inc.get("ocurrido") or "")}</td>'
                f'<td class="tenue">{e(_resumen_momento(inc))}</td>'
                f'<td>{e(inc.get("causa") or "—")}{falta}</td></tr>'
            )
        aviso = (
            f'<div class="aviso mal"><b>⚠ {len(abiertas)} incidencia(s) abierta(s).</b> '
            f'Antes de corregir hay que explicar la causa.'
            f'<table><tr><th>Id</th><th>Vídeo</th><th>Fase</th><th>Se esperaba</th>'
            f'<th>Ha pasado</th><th>Momento</th><th>Causa</th></tr>'
            f'{"".join(filas)}</table></div>'
        )
    else:
        aviso = '<p class="tenue">No hay incidencias abiertas.</p>'

    form = f'''
<h3>Informar de una incidencia</h3>
<p class="tenue">Si un vídeo o un proceso no ha salido como esperabas, cuéntalo aquí con el máximo
detalle. Antes de tocar nada se apunta y se explica la causa; si no puede repetirse, se convierte
en una regla fija.</p>
<form method="post" action="/incidencias" style="flex-direction:column;align-items:stretch;max-width:800px">
<div style="display:flex;gap:.5rem;flex-wrap:wrap">
<label>Vídeo<select name="video">{_opciones_videos()}</select></label>
<label>Fase<select name="fase">{_opciones_fases()}</select></label>
</div>
<label>Qué esperabas<textarea name="esperado" rows="3" required placeholder="Qué debería haber pasado, con el máximo detalle"></textarea></label>
<label>Qué ha pasado<textarea name="ocurrido" rows="3" required placeholder="Qué ha pasado en realidad"></textarea></label>
<label>Momento exacto (fase, paso, plano, minuto del vídeo, hora del log)
<input name="momento" size="60" placeholder="p. ej. verificación, afirmación 4, 01:13, 19:22"></label>
<div style="display:flex;gap:.5rem;flex-wrap:wrap">
<label>Plano (si aplica)<input name="plano" size="6" inputmode="numeric"></label>
<label>Marca de tiempo<input name="marca_tiempo" size="10" placeholder="mm:ss"></label>
</div>
<button type="submit">Registrar incidencia</button>
</form>
<p class="tenue">También desde la terminal: <code>python -m pipeline.incidencias informar …</code>.
Las reglas fijas están en <code>docs/REGLAS_FIJAS.md</code>.</p>
'''
    return f"<h2>Incidencias</h2>{aviso}{form}"


def pagina_detalle(inc_id: str, mensaje: str = "", ok: bool = True) -> str:
    inc = incidencias.leer(inc_id)
    aviso = f'<div class="aviso {"ok" if ok else "mal"}">{mensaje}</div>' if mensaje else ""
    causa_txt = inc.get("causa") or ""
    decision = inc.get("decision") or ""
    puede = incidencias.puede_pasar_a_arreglo(inc)
    bloqueo = "" if causa_txt else (
        '<p class="aviso espera">Falta la causa: la incidencia sigue abierta y no se puede pasar a arreglo.</p>'
    )
    regla = inc.get("regla") or {}
    regla_html = ""
    if regla:
        regla_html = (f'<p>Regla fija <code>{e(regla.get("id") or "")}</code>: '
                      f'{e(regla.get("titulo") or regla.get("regla") or "")}</p>')
    extracto = inc.get("extracto_log") or ""
    log_html = (f'<h3>Extracto del log</h3><pre style="white-space:pre-wrap;background:#f7f7f7;padding:1rem">'
                f'{e(extracto)}</pre>' if extracto else "")
    mom = e(_resumen_momento(inc))
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Incidencia {e(inc["id"])}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:2rem;max-width:900px;color:#222}}
h1{{margin-top:0}} label{{display:flex;flex-direction:column;font-size:.85rem;margin:.4rem 0}}
input,select,textarea,button{{font-size:1rem;padding:.3rem}}
.aviso{{padding:.6rem;border-radius:.3rem;margin:1rem 0}}
.ok{{background:#d6f5d6}} .mal{{background:#fbd5d5}} .espera{{background:#fff1c2;color:#7a5a00}}
.tenue{{color:#888;font-size:.85rem}} code{{background:#f4f4f4;padding:.15rem .3rem}}
.chip{{display:inline-block;padding:.1rem .45rem;border-radius:.8rem;font-size:.8rem;background:#eee}}
</style></head><body>
<p><a href="/">← Volver al panel</a></p>
<h1>Incidencia <code>{e(inc["id"])}</code> <span class="chip">{e(inc.get("estado") or "")}</span></h1>
{aviso}
<p class="tenue">{e(inc.get("video") or "sin vídeo")} · {e(inc.get("titulo") or "")} · fase {e(inc.get("fase") or "—")}
· origen {e(inc.get("origen") or "")} · creada {e((inc.get("creado") or "").replace("T", " ")[:16])}</p>
<p><b>Se esperaba:</b> {e(inc.get("esperado") or "")}</p>
<p><b>Ha pasado:</b> {e(inc.get("ocurrido") or "")}</p>
<p><b>Momento:</b> {mom}</p>
<p><b>Causa:</b> {e(causa_txt) if causa_txt else "— (aún no explicada)"}</p>
<p><b>Decisión:</b> {e(decision) or "— (pendiente)"}</p>
{regla_html}{bloqueo}{log_html}
<h2>Actualizar</h2>
<form method="post" action="/incidencias/actualizar" style="display:flex;flex-direction:column;align-items:stretch">
<input type="hidden" name="id" value="{e(inc["id"])}">
<label>Causa (obligatoria antes de arreglar o cerrar)
<textarea name="causa" rows="4" required>{e(causa_txt)}</textarea></label>
<label>Decisión
<select name="decision">
<option value=""{"" if decision else " selected"}>(pendiente)</option>
<option value="puntual"{" selected" if decision == "puntual" else ""}>Puntual (no se espera que vuelva a pasar)</option>
<option value="regla_fija"{" selected" if decision == "regla_fija" else ""}>Regla fija (no puede repetirse nunca)</option>
</select></label>
<div id="regla" style="{"display:none" if decision != "regla_fija" else ""}">
<label>Texto de la regla fija<textarea name="regla" rows="3">{e((regla.get("regla") or "") if regla else "")}</textarea></label>
<label>Cómo se exige (comprobador, test, guarda del pipeline)
<textarea name="exigencia" rows="2">{e((regla.get("como_se_exige") or "") if regla else "")}</textarea></label>
<label>Título corto (opcional)<input name="titulo" value="{e((regla.get("titulo") or "") if regla else "")}"></label>
</div>
<div style="display:flex;gap:.5rem;flex-wrap:wrap;margin-top:.5rem">
<button type="submit" name="accion" value="guardar">Guardar causa y decisión</button>
<button type="submit" name="accion" value="en_arreglo"{" disabled" if not puede and inc.get("estado") != "en_arreglo" else ""}>Pasar a arreglo</button>
<button type="submit" name="accion" value="cerrar">Cerrar</button>
</div>
</form>
<script>
const sel = document.querySelector('select[name=decision]');
const caja = document.getElementById('regla');
if (sel) sel.addEventListener('change', () => {{ caja.style.display = sel.value === 'regla_fija' ? '' : 'none'; }});
</script>
</body></html>"""


def informar(campos: dict) -> str:
    """Crea la incidencia a partir del formulario del panel. Devuelve el texto del aviso."""
    vid = (campos.get("video") or "").strip()
    carpeta = cola.carpeta_de_id(vid) if vid else None
    inc = incidencias.registrar(
        campos.get("esperado") or "",
        campos.get("ocurrido") or "",
        carpeta=carpeta,
        fase=(campos.get("fase") or "otro").strip() or "otro",
        plano=(campos.get("plano") or "").strip() or None,
        marca_tiempo=(campos.get("marca_tiempo") or "").strip() or None,
        momento_texto=(campos.get("momento") or "").strip() or None,
        origen="panel",
    )
    return f"Incidencia {inc['id']} registrada (abierta). Explica la causa antes de corregir nada."


def actualizar(campos: dict) -> tuple[str, str, bool]:
    """Aplica el formulario de detalle. Devuelve (id, mensaje, ok)."""
    inc_id = (campos.get("id") or "").strip()
    if not inc_id:
        raise ValueError("Falta el id de la incidencia")
    accion = campos.get("accion") or "guardar"
    causa = (campos.get("causa") or "").strip()
    if causa:
        incidencias.poner_causa(inc_id, causa)
    decision = (campos.get("decision") or "").strip()
    if decision:
        kwargs = {}
        if decision == "regla_fija":
            kwargs["regla"] = campos.get("regla")
            kwargs["como_se_exige"] = campos.get("exigencia")
            kwargs["titulo"] = campos.get("titulo") or None
        incidencias.decidir(inc_id, decision, **kwargs)
    if accion == "en_arreglo":
        incidencias.pasar_a_arreglo(inc_id)
        return inc_id, "Incidencia en arreglo. Ya se puede corregir.", True
    if accion == "cerrar":
        incidencias.cerrar(inc_id)
        return inc_id, "Incidencia cerrada.", True
    return inc_id, "Causa y decisión guardadas. La incidencia sigue abierta hasta pasar a arreglo o cerrarla.", True
