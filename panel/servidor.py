"""Servidor HTTP del panel (solo biblioteca estándar). Escucha únicamente en 127.0.0.1."""
import html
import json
import os
import socket
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from panel import cola, incidencias_ui, trabajos
from pipeline import agentes

HOST = "127.0.0.1"
PUERTO = 8765
HOSTS_PERMITIDOS = {"127.0.0.1", "localhost"}
REFRESCO_MS = 5000

e = html.escape
COLA: trabajos.ColaTrabajos | None = None  # la crea crear_servidor()

ESTADOS_COLA = {
    None: ("", "Sin lanzar"),
    trabajos.EN_COLA: ("", "En cola"),
    trabajos.EN_CURSO: ("actual", "En curso"),
    trabajos.ESPERANDO: ("espera", "Esperando aprobación"),
    trabajos.ERROR: ("error", "ERROR"),
    trabajos.INTERRUMPIDO: ("espera", "Interrumpido"),
    trabajos.COMPLETADO: ("hecho", "Completado"),
    trabajos.ESPERANDO_IMAGENES: ("espera", "Esperando imágenes (importar)"),
    trabajos.PAUSADO_CUOTA: ("espera", "Pausado por cuota"),
    trabajos.PROGRAMADO: ("espera", "En espera (no lanzado)"),
}

CSS = """
body{font-family:system-ui,sans-serif;margin:2rem;max-width:1200px;color:#222}
h1{margin-top:0} h2{margin-top:2rem}
table{border-collapse:collapse;width:100%} th,td{border-bottom:1px solid #ddd;padding:.4rem .5rem;text-align:left;vertical-align:top}
th{background:#f4f4f4} .chip{display:inline-block;padding:.1rem .45rem;border-radius:.8rem;font-size:.8rem;margin:.1rem;background:#eee;color:#666}
.hecho{background:#d6f5d6;color:#165c16} .error{background:#fbd5d5;color:#8a1111} .actual{outline:2px solid #2a62c9;color:#2a62c9;background:#e6efff}
.listo{background:#165c16;color:#fff} code{background:#f4f4f4;padding:.15rem .3rem;font-size:.8rem;word-break:break-all}
form{display:flex;gap:.5rem;flex-wrap:wrap;align-items:end} label{display:flex;flex-direction:column;font-size:.85rem}
input,select,button{font-size:1rem;padding:.3rem} .aviso{padding:.6rem;border-radius:.3rem;margin:1rem 0}
.espera{background:#fff1c2;color:#7a5a00} button.mini{font-size:.8rem;padding:.1rem .4rem;margin:.1rem 0}
.ok{background:#d6f5d6} .mal{background:#fbd5d5} .tenue{color:#888;font-size:.85rem}
"""


def _chips(v: dict) -> str:
    if v["error"]:
        return f'<span class="chip error">{e(v["error"])}</span>'
    partes = []
    for et in v["etapas"]:
        clase = et["estado"] if et["estado"] != "pendiente" else ""
        if et["clave"] == v["actual"]:
            clase += " actual"
        titulo = "; ".join(et["motivos"]) or et["estado"]
        if et["clave"] in cola.ETAPAS_SIN_HERRAMIENTA and et["estado"] != "hecho":
            titulo += " (aún no existe en el pipeline)"
        partes.append(f'<span class="chip {clase}" title="{e(titulo)}">{e(et["nombre"])}</span>')
    clase = "listo actual" if v["actual"] == cola.LISTO else ""
    partes.append(f'<span class="chip {clase}">Listo</span>')
    return "".join(partes)


def _boton(vid: str, accion: str, texto: str) -> str:
    return (f'<form method="post" action="/accion" style="display:inline">'
            f'<input type="hidden" name="video" value="{e(vid)}"><input type="hidden" name="accion" value="{accion}">'
            f'<button class="mini">{e(texto)}</button></form>')


def _celda_cola(v: dict) -> str:
    info = v.get("cola") or {}
    est = info.get("estado")
    vid = cola.id_video(v["carpeta"])
    ocupado = COLA is not None and COLA.ocupado(v["carpeta"])
    clase, texto = ESTADOS_COLA.get(est, ("", est or ""))
    if est == trabajos.EN_CURSO and info.get("paso"):
        texto += f": {cola.NOMBRES.get(info['paso'], info['paso'])}"
    partes = [f'<span class="chip {clase}">{e(texto)}</span>']
    if info.get("aprobado_pago"):
        partes.append('<span class="chip" title="Pasos de pago aprobados">💶 aprobado</span>')
    if info.get("motivo"):
        partes.append(f'<br><span class="tenue">{e(info["motivo"])}</span>')
    claves_cola = {clave for clave, _, _ in trabajos.PASOS}
    falta_algo = any(et["estado"] != "hecho" for et in v["etapas"] if et["clave"] in claves_cola)
    if not ocupado and not v["error"] and falta_algo and est in trabajos.RELANZABLES | {trabajos.EN_COLA}:
        nombre = {None: "Lanzar", trabajos.ERROR: "Reintentar", trabajos.PAUSADO_CUOTA: "Reanudar ya",
                  trabajos.PROGRAMADO: "Lanzar ahora"}.get(est, "Relanzar")
        partes.append("<br>" + _boton(vid, "lanzar", nombre))
        if not info.get("aprobado_pago"):
            partes.append(_boton(vid, "aprobar", "Aprobar pago y lanzar"))
    return "".join(partes)


def filas_cola() -> str:
    vids = cola.videos()
    if not vids:
        return f'<tr><td colspan="7" class="tenue">Todavía no hay vídeos.<br>{texto_agentes()}</td></tr>'
    filas = []
    for v in vids:
        actual = cola.NOMBRES.get(v["actual"], v["actual"])
        cmd = cola.siguiente_comando(v) if not v["error"] else ""
        filas.append(
            f'<tr><td>{e(v["canal"])}</td><td><b>{e(v["titulo"])}</b><br>'
            f'<span class="tenue">{e(v["carpeta"].name)} · {e(v["creado"][:16].replace("T", " "))}</span></td>'
            f'<td><b>{e(actual)}</b></td><td>{_chips(v)}</td><td>{_celda_cola(v)}</td>'
            f'<td><a href="/costes?video={quote(cola.id_video(v["carpeta"]))}">{e(v.get("coste") or "ver")}</a></td>'
            f'<td>{f"<details><summary class=tenue>ver</summary><code>{e(cmd)}</code></details>" if cmd else ""}</td></tr>')
    resumen = COLA.resumen() if COLA else None
    if resumen:
        pausa = (' · <b class="error chip">EN PAUSA: hay gastos raros sin revisar (arriba)</b>'
                 if resumen.get("pausada") else "")
        filas.append(f'<tr><td colspan="7" class="tenue">Vídeos en marcha: {resumen["en_marcha"]} de '
                     f'{resumen["max_paralelo"]} como máximo · esperando turno: {resumen["en_espera"]}{pausa}'
                     f'<br>{texto_agentes()}</td></tr>')
    return "\n".join(filas)


def texto_agentes() -> str:
    """«Agentes trabajando: 1 de 2 (claude: guion…)», entre TODOS los procesos (panel y terminal)."""
    from pipeline import agentes
    try:
        est = agentes.estado()
    except Exception as ex:  # noqa: BLE001
        return f"Agentes: no se pudo leer ({e(str(ex))})"
    detalle = ", ".join(f"{o.get('tipo', '?')}: {o.get('detalle', '')[:40]}" for o in est["ocupados"])
    return (f"Agentes trabajando (Claude, Codex, navegador…): <b>{len(est['ocupados'])} de {est['maximo']}</b> como máximo"
            + (f" · {e(detalle)}" if detalle else ""))


def _hora(epoch) -> str:
    from datetime import datetime
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%dT%H:%M") if epoch else ""


def pagina_estimacion(campos: dict) -> str:
    """Paso intermedio al crear vídeos: enseña la estimación y pide «Lanzar ahora» o «Esperar»."""
    from pipeline import estimar
    titulos = [t.strip() for t in campos.get("titulo", "").splitlines() if t.strip()][:20]
    if not titulos:
        raise ValueError("Escribe al menos un título")
    try:
        minutos = float(campos["minutos"].replace(",", ".")) if campos.get("minutos") else None
    except ValueError:
        raise ValueError("Minutos no válidos")
    est = estimar.estimar(campos.get("canal", ""), minutos)
    n = len(titulos)
    t = est["claude_total"]
    ocultos = "".join(f'<input type="hidden" name="{k}" value="{e(campos.get(k, ""))}">'
                      for k in ("canal", "titulo", "minutos", "aprobar"))
    reinicio = (est.get("ventana_actual") or {}).get("reinicio")
    recomendado = est["recomendacion"] == "lanzar"
    total = (f"<p><b>{n} vídeo(s)</b> · Claude ~{t['ventana_5h'] * n:.0%} de la ventana de 5 h en total"
             f" · ai33 ~{estimar._miles(est['pago_total']['creditos_ai33'] * n)} créditos"
             + (f" · {est['pago_total']['eur'] * n:.2f} €" if est["pago_total"]["eur"] is not None else "") + "</p>"
             if n > 1 else "")
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Estimación antes de lanzar</title>
<style>{CSS}</style></head><body><p><a href="/">← Volver al panel (no crea nada)</a></p>
<h1>Estimación antes de lanzar</h1>
<p>{e(", ".join(titulos))}</p>{total}
<pre style="white-space:pre-wrap;background:#f7f7f7;padding:1rem">{e(estimar.texto(est))}</pre>
<div class="aviso {'ok' if recomendado else 'espera'}"><b>{'Recomendado: lanzar ahora.' if recomendado else 'Recomendado: esperar.'}</b> {e(est['motivo'])}</div>
<form method="post" action="/nuevo">{ocultos}<input type="hidden" name="modo" value="lanzar">
<button type="submit">▶ Lanzar ahora</button></form>
<form method="post" action="/nuevo" style="margin-top:1rem">{ocultos}<input type="hidden" name="modo" value="esperar">
<label>Lanzar solo a esta hora (vacío = cuando yo lo lance)<input type="datetime-local" name="cuando" value="{_hora(reinicio)}"></label>
<button type="submit">⏸ Esperar</button></form>
<p class="tenue">Ninguna opción gasta nada todavía. «Esperar» crea el vídeo en estado «En espera»: se lanza solo a la hora
elegida (o al pulsar «Lanzar ahora» en la cola). Si lanzas con la ventana por encima del máximo, el vídeo se pausa
por cuota y sigue solo cuando se reinicie.</p></body></html>"""


def seccion_gastos() -> str:
    """«Gasto 7 días» y «Gasto 30 días» lado a lado, por canal y fase, y los gastos raros sin revisar."""
    from pipeline import gastos
    try:
        vids = gastos.videos_con_costes()
        resumenes = [gastos.resumen(d, vids) for d in gastos.DIAS_POR_DEFECTO]
        raros = gastos.sin_revisar(gastos.anomalias(vids, max(gastos.DIAS_POR_DEFECTO)))
    except Exception as ex:  # noqa: BLE001
        return f'<div class="aviso mal">No se pudo calcular el gasto: {e(str(ex))}</div>'
    bloques = []
    for r in resumenes:
        filas = gastos.tabla([r])
        cuerpo = "".join(
            f'<tr{" style=font-weight:bold" if "TOTAL" in f[1] else ""}><td>{e(f[0])}</td><td>{e(f[1])}</td>'
            f'<td>{e(f[2])}</td></tr>' for f in filas[1:])
        bloques.append(f'<div style="flex:1;min-width:320px"><h3>Gasto {r["dias"]} días</h3><table>'
                       f'<tr><th>Canal</th><th>Fase</th><th>Gasto</th></tr>{cuerpo}</table></div>')
    aviso = ""
    if raros:
        lista = "".join(f'<li>[{e(a["canal"])} · {e(a["fase"])}] {e(a["titulo"] or "")}: {e(a["motivo"])}</li>'
                        for a in raros)
        aviso = (f'<div class="aviso mal"><b>⚠ {len(raros)} gasto(s) que no encajan con lo normal.</b> La cola no '
                 f'empieza vídeos nuevos hasta que los revises.<ul>{lista}</ul>'
                 f'<form method="post" action="/gastos/revisado"><button>Los he revisado: seguir produciendo</button>'
                 f'</form></div>')
    return (f'<h2>Gasto</h2>{aviso}<div style="display:flex;gap:2rem;flex-wrap:wrap">{"".join(bloques)}</div>'
            '<p class="tenue">Lo reutilizado no suma. «cr. ai33» = créditos de la voz (sin precio en € hasta poner '
            'OPENSPEAKER_EUR_POR_CREDITO en .env). Desde la terminal: python -m pipeline.gastos</p>')


def pagina(mensaje: str = "", ok: bool = True) -> str:
    canales = cola.canales()
    n_por_canal: dict[str, int] = {}
    for v in cola.videos():
        n_por_canal[v["canal"]] = n_por_canal.get(v["canal"], 0) + 1
    filas_canales = "\n".join(
        f'<tr><td><code>{e(c["id"])}</code></td><td>{e(c["nombre"])}</td><td>{e(c["idioma"])}</td>'
        f'<td>{e(c["nicho"])}</td><td>{e(c["estilo"])}</td><td>{e(str(c["duracion"]))}</td>'
        f'<td>{n_por_canal.get(c["id"], 0)}</td></tr>'
        + (f'<tr><td></td><td colspan="6" class="aviso mal">{e(c["error"])}</td></tr>' if c["error"] else "")
        for c in canales)
    opciones = "".join(f'<option value="{e(c["id"])}">{e(c["nombre"])} ({e(c["id"])})</option>'
                       for c in canales if not c["error"])
    aviso = f'<div class="aviso {"ok" if ok else "mal"}">{mensaje}</div>' if mensaje else ""
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<title>Panel de producción</title><style>{CSS}</style></head><body>
<h1>Panel de producción</h1>{aviso}
{seccion_gastos()}
{incidencias_ui.seccion()}
<h2>Canales</h2>
<table><tr><th>Id</th><th>Nombre</th><th>Idioma</th><th>Nicho</th><th>Estilo</th><th>Duración</th><th>Vídeos</th></tr>
{filas_canales}</table>
<h2>Vídeo nuevo</h2>
<form method="post" action="/estimar">
<label>Canal<select name="canal" required>{opciones}</select></label>
<label>Título o idea (uno por línea para crear varios)<textarea name="titulo" rows="3" cols="50" required></textarea></label>
<label>Minutos (opcional)<input name="minutos" size="5" inputmode="decimal"></label>
<label><span><input type="checkbox" name="aprobar" value="1"> Aprobar pasos de pago (voz ai33…)</span></label>
<button type="submit">Ver estimación…</button></form>
<p class="tenue">Antes de crear nada verás cuánta cuota gastará (Claude, ChatGPT, imágenes, créditos de ai33) y
eliges «Lanzar ahora» o «Esperar».</p>
<p class="tenue">Sin «aprobar pasos de pago», el vídeo hace guion y verificación y se para en «esperando aprobación»
antes de la voz. Lo ya hecho nunca se repite: al reintentar o relanzar sigue desde el primer paso sin terminar.</p>
<h2>Ajustes de la cola</h2>
<form method="post" action="/ajustes"><label>Máximo de vídeos en paralelo
<input name="max_paralelo" type="number" min="1" max="{trabajos.MAX_PARALELO_TOPE}" value="{COLA.max_paralelo if COLA else trabajos.leer_max_paralelo()}"></label>
<label>Máximo de agentes trabajando a la vez (Claude, Codex, navegador)
<input name="agentes_max_paralelo" type="number" min="1" max="{agentes.TOPE}" value="{agentes.maximo()}"></label>
<button type="submit">Guardar</button></form>
<p class="tenue">Los agentes cuentan en todos los procesos a la vez (panel y terminal). Si están todos ocupados, el
siguiente espera su turno sin gastar nada.</p>
<h2>Cola de producción</h2>
<table><thead><tr><th>Canal</th><th>Vídeo</th><th>Paso actual</th><th>Etapas</th><th>Cola</th><th>Coste</th><th>Comando manual</th></tr></thead>
<tbody id="cola">{filas_cola()}</tbody></table>
<p class="tenue">Se actualiza sola cada {REFRESCO_MS // 1000} s.</p>
<script>
setInterval(async () => {{
  try {{ const r = await fetch('/cola'); if (r.ok) document.getElementById('cola').innerHTML = await r.text(); }} catch (_) {{}}
}}, {REFRESCO_MS});
</script></body></html>"""


def pagina_costes(carpeta) -> str:
    """Desglose de coste de un vídeo (se calcula al momento, sin escribir nada)."""
    from pipeline import costes
    d = costes.calcular(carpeta)
    filas = []
    for f in d["fases"].values():
        extra = (f" + {round(f['creditos_ai33']):,} créditos ai33".replace(",", ".")
                 if f["creditos_ai33"] and costes.eur_por_credito_ai33() is None else "")
        filas.append(f'<tr><th colspan="5">{e(f["nombre"])}: {e(costes.eur(f["total_eur"]) + extra)}</th></tr>')
        if not f["lineas"]:
            filas.append('<tr><td colspan="5" class="tenue">Sin datos</td></tr>')
        for l in f["lineas"]:
            orig = l.get("coste_original") or {}
            usd = f' ({orig["importe"]} $)' if orig.get("moneda") == "USD" else ""
            filas.append(f'<tr><td>{e(l["concepto"])}</td><td>{e(l["proveedor"])}</td><td>{e(l["tipo"])}</td>'
                         f'<td>{e(costes.eur(l["coste_eur"]) + usd)}{" [estimado]" if l["estimado"] else ""}</td>'
                         f'<td class="tenue">{e(" · ".join(x for x in (l["unidades"], l["nota"]) if x))}</td></tr>')
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Coste · {e(d["titulo"] or "")}</title>
<style>{CSS}</style></head><body><p><a href="/">← Volver al panel</a></p>
<h1>Coste: {e(d["titulo"] or "")}</h1><p class="tenue">{e(d["canal"] or "")} · {e(d["carpeta"])}</p>
<table><tr><th>Concepto</th><th>Proveedor</th><th>Tipo</th><th>Coste</th><th>Uso</th></tr>{"".join(filas)}</table>
<h2>Total: {e(costes.total_corto(d))}</h2>
<p class="tenue">Guardado también en la carpeta del vídeo: costes.md y costes.json.</p></body></html>"""


class Manejador(BaseHTTPRequestHandler):
    server_version = "PanelSabiasQue"

    def log_message(self, formato, *args):  # silencioso salvo errores
        pass

    def log_error(self, formato, *args):
        print(f"[panel] {self.address_string()} {formato % args}", file=sys.stderr, flush=True)

    def _host_valido(self) -> bool:
        # Defensa extra contra DNS rebinding: solo se aceptan peticiones dirigidas a localhost.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        return host in HOSTS_PERMITIDOS

    def _enviar(self, codigo: int, cuerpo: str, tipo: str = "text/html; charset=utf-8", cabeceras=None):
        datos = cuerpo.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        self.send_header("Cache-Control", "no-store")
        for k, val in (cabeceras or {}).items():
            self.send_header(k, val)
        self.end_headers()
        self.wfile.write(datos)

    def do_GET(self):
        if not self._host_valido():
            return self._enviar(403, "Solo localhost", "text/plain; charset=utf-8")
        url = urlparse(self.path)
        q = parse_qs(url.query)
        if url.path == "/":
            mensaje, ok = "", True
            if "ok" in q:
                mensaje = e(q["ok"][0])
            elif "error" in q:
                mensaje, ok = e(q["error"][0]), False
            return self._enviar(200, pagina(mensaje, ok))
        if url.path == "/costes":
            try:
                return self._enviar(200, pagina_costes(cola.carpeta_de_id((q.get("video") or [""])[0])))
            except ValueError as ex:
                return self._enviar(404, e(str(ex)), "text/plain; charset=utf-8")
        if url.path == "/cola":
            if COLA and COLA.resumen().get("pausada"):
                COLA.reanudar()  # por si se revisaron desde la terminal (python -m pipeline.gastos --revisado)
            return self._enviar(200, filas_cola())
        if url.path == "/api/cola":
            datos = [{**{k: val for k, val in v.items() if k != "carpeta"}, "carpeta": str(v["carpeta"].name)}
                     for v in cola.videos()]
            return self._enviar(200, json.dumps(datos, ensure_ascii=False), "application/json; charset=utf-8")
        if url.path == "/incidencias":
            inc_id = (q.get("id") or [""])[0]
            if not inc_id:
                return self._redirigir("/")
            try:
                mensaje, ok = "", True
                if "ok" in q:
                    mensaje = e(q["ok"][0])
                elif "error" in q:
                    mensaje, ok = e(q["error"][0]), False
                return self._enviar(200, incidencias_ui.pagina_detalle(inc_id, mensaje, ok))
            except (ValueError, FileNotFoundError) as ex:
                return self._enviar(404, e(str(ex)), "text/plain; charset=utf-8")
        self._enviar(404, "No encontrado", "text/plain; charset=utf-8")

    def _redirigir(self, destino: str):
        self._enviar(303, "", cabeceras={"Location": destino})

    def do_POST(self):
        if not self._host_valido():
            return self._enviar(403, "Solo localhost", "text/plain; charset=utf-8")
        origen = self.headers.get("Origin")
        if origen and urlparse(origen).hostname not in HOSTS_PERMITIDOS:
            return self._enviar(403, "Origen no permitido", "text/plain; charset=utf-8")
        ruta = urlparse(self.path).path
        largo = min(int(self.headers.get("Content-Length") or 0), 20_000)
        campos = {k: v[0].strip() for k, v in parse_qs(self.rfile.read(largo).decode("utf-8")).items()}
        try:
            if ruta == "/nuevo":
                return self._redirigir(self._nuevo(campos))
            if ruta == "/accion":
                return self._redirigir(self._accion(campos))
            if ruta == "/gastos/revisado":
                from pipeline import gastos
                pendientes = gastos.sin_revisar()
                gastos.marcar_revisados(a["id"] for a in pendientes)
                if COLA:
                    COLA.reanudar()
                return self._redirigir("/?ok=" + quote(f"{len(pendientes)} gasto(s) marcados como revisados; "
                                                       "la cola sigue."))
            if ruta == "/ajustes":
                partes = []
                if campos.get("max_paralelo"):
                    n = COLA.cambiar_max_paralelo(campos.get("max_paralelo")) if COLA else \
                        trabajos.guardar_max_paralelo(campos.get("max_paralelo"))
                    partes.append(f"Máximo de vídeos en paralelo: {n}")
                if campos.get("agentes_max_paralelo"):
                    partes.append(f"Máximo de agentes a la vez: {agentes.guardar_maximo(campos['agentes_max_paralelo'])}")
                return self._redirigir("/?ok=" + quote(" · ".join(partes) or "Nada que cambiar"))
            if ruta == "/estimar":
                return self._enviar(200, pagina_estimacion(campos))
            if ruta == "/incidencias":
                return self._redirigir("/?ok=" + quote(incidencias_ui.informar(campos)))
            if ruta == "/incidencias/actualizar":
                inc_id, mensaje, _ok = incidencias_ui.actualizar(campos)
                return self._redirigir("/incidencias?id=" + quote(inc_id) + "&ok=" + quote(mensaje))
        except Exception as ex:  # noqa: BLE001 - se enseña al usuario
            if urlparse(self.path).path.startswith("/incidencias"):
                inc_id = campos.get("id") or ""
                destino = "/incidencias?id=" + quote(inc_id) + "&error=" if inc_id else "/?error="
                return self._redirigir(destino + quote(str(ex)))
            return self._redirigir("/?error=" + quote(str(ex)))
        self._enviar(404, "No encontrado", "text/plain; charset=utf-8")

    def _nuevo(self, campos: dict) -> str:
        titulos = [t.strip() for t in campos.get("titulo", "").splitlines() if t.strip()]
        if not titulos:
            raise ValueError("Escribe al menos un título")
        modo = campos.get("modo") or ("lanzar" if campos.get("lanzar") == "1" else "esperar")
        aprobar = campos.get("aprobar") == "1"
        cuando = None
        if modo == "esperar" and campos.get("cuando"):
            from datetime import datetime
            try:
                cuando = datetime.strptime(campos["cuando"], "%Y-%m-%dT%H:%M").timestamp()
            except ValueError:
                raise ValueError("Hora no válida")
        creadas = []
        for t in titulos[:20]:
            carpeta = cola.crear_video(campos.get("canal", ""), t, campos.get("minutos"))
            creadas.append(cola._ruta(carpeta))
            if COLA and modo == "lanzar":
                COLA.lanzar(carpeta, aprobar_pago=aprobar)
            elif COLA:
                trabajos._guardar_panel(carpeta, aprobado_pago=aprobar)
                COLA.programar(carpeta, cuando)
        sufijo = {"lanzar": " y en la cola"}.get(modo, " en espera" + (f" hasta el {campos['cuando'].replace('T', ' ')}"
                                                                       if cuando else " (lánzalos cuando quieras)"))
        texto = f"{len(creadas)} vídeo(s) creado(s){sufijo}: " + ", ".join(creadas)
        return "/?ok=" + quote(texto)

    def _accion(self, campos: dict) -> str:
        if COLA is None:
            raise ValueError("La cola no está activa")
        carpeta = cola.carpeta_de_id(campos.get("video", ""))
        accion = campos.get("accion")
        if accion == "lanzar":
            COLA.lanzar(carpeta)
        elif accion == "aprobar":
            COLA.lanzar(carpeta, aprobar_pago=True)
        else:
            raise ValueError("Acción desconocida")
        return "/?ok=" + quote(f"En la cola: {cola.id_video(carpeta)} (sigue desde el primer paso sin terminar)")


class ServidorLocal(ThreadingHTTPServer):
    """En Windows, SO_REUSEADDR deja que dos procesos abran el mismo puerto: se desactiva y se pide uso exclusivo,
    así una segunda copia del panel falla al arrancar en vez de «compartir» el puerto."""
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def panel_activo(puerto: int, timeout: float = 2.0) -> bool:
    """¿Hay ya un panel respondiendo en 127.0.0.1:puerto?"""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://{HOST}:{puerto}/cola", timeout=timeout) as r:
            return Manejador.server_version in (r.headers.get("Server") or "")
    except Exception:  # noqa: BLE001
        return False


def crear_servidor(puerto: int = PUERTO, cola_trabajos: "trabajos.ColaTrabajos | None" = None) -> ThreadingHTTPServer:
    """Crea el servidor (127.0.0.1 fijo: no se ve desde la red) y la cola, recuperando lo que quedó a medias."""
    global COLA
    servidor = ServidorLocal((HOST, puerto), Manejador)
    COLA = cola_trabajos or trabajos.ColaTrabajos()
    COLA.recuperar()
    return servidor
