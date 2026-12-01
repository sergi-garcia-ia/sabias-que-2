"""Proveedores de la imagen de fondo de la miniatura (enchufables).

Cada proveedor tiene: nombre, de_pago, coste_estimado (texto) y generar(prompt, destino, aspecto) -> dict.
Se elige con MINIATURA_PROVEEDOR en .env o con «miniatura.proveedor» en el canal (por defecto «local»).
- local:       gratis, sin red. Fondo dramático generado con Pillow (degradado, foco de luz, grano, viñeta).
               Sirve para ver la composición; no es una imagen real.
- openspeaker: Imagen 3 a través de ai33/OpenSpeaker (misma clave y saldo que la voz). 550 créditos por imagen 1K.
- gemini:      «Nano Banana» (gemini-2.5-flash-image) con GEMINI_API_KEY de Google AI Studio. ~0,04 USD/imagen.
- fal:         FLUX schnell en fal.ai con FAL_KEY. ~0,003 USD/imagen.
- grok:        Grok Imagine (xAI) con XAI_API_KEY. grok-imagine-image-2.0 a 1K: 0,04 USD/imagen.
- chatgpt:     la herramienta de imágenes de ChatGPT a través del CLI de Codex, con la sesión de la
               suscripción de ChatGPT de Sergi (`codex login`, una vez). Sin coste extra (cuenta en sus límites).
Para añadir otro: una clase con la misma forma y una entrada en PROVEEDORES.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from pipeline import agentes, fragmentos
from pipeline.config import clave
from pipeline.cuota import PausaCuota, reanudar_de_texto

ASPECTOS = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1080, 1080)}


class ErrorMiniatura(RuntimeError):
    pass


def _http(url: str, datos: dict | None = None, cabeceras: dict | None = None, timeout: float = 120,
          metodo: str | None = None) -> dict:
    cuerpo = json.dumps(datos).encode("utf-8") if datos is not None else None
    req = urllib.request.Request(url, data=cuerpo, method=metodo or ("POST" if cuerpo else "GET"),
                                 headers={"Content-Type": "application/json", "User-Agent": "sabias-que-pipeline/1.0",
                                          **(cabeceras or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        detalle = e.read().decode("utf-8", "replace")[:300]
        raise ErrorMiniatura(f"HTTP {e.code} en {url.split('?')[0]}: {detalle}") from e
    except urllib.error.URLError as e:
        raise ErrorMiniatura(f"Sin conexión con {url.split('?')[0]}: {e}") from e


def _descargar(url: str, destino: Path) -> Path:
    req = urllib.request.Request(url, headers={"User-Agent": "sabias-que-pipeline/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            destino.write_bytes(r.read())
    except urllib.error.URLError as e:
        raise ErrorMiniatura(f"No se ha podido descargar la imagen: {e}") from e
    return destino


class Local:
    nombre, de_pago, coste_estimado = "local", False, "gratis"

    def generar(self, prompt: str, destino: Path, aspecto: str = "16:9") -> dict:
        from PIL import Image, ImageChops, ImageDraw, ImageFilter
        ancho, alto = ASPECTOS.get(aspecto, ASPECTOS["16:9"])
        rnd = random.Random(int(hashlib.sha256(prompt.encode()).hexdigest()[:8], 16))
        paletas = [((18, 6, 4), (120, 28, 12), (255, 150, 60)), ((4, 8, 18), (20, 50, 100), (255, 200, 120)),
                   ((10, 10, 10), (70, 50, 30), (255, 190, 90)), ((14, 4, 16), (90, 20, 60), (255, 120, 80))]
        oscuro, medio, luz = paletas[rnd.randrange(len(paletas))]
        img = Image.new("RGB", (ancho, alto), oscuro)
        px = img.load()
        cx, cy = ancho * rnd.uniform(0.62, 0.78), alto * rnd.uniform(0.35, 0.5)
        radio = math.hypot(ancho, alto) * 0.55
        for y in range(alto):
            for x in range(0, ancho):
                d = min(1.0, math.hypot(x - cx, y - cy) / radio)
                t = (1 - d) ** 2.2
                px[x, y] = tuple(int(oscuro[i] + (medio[i] - oscuro[i]) * t + (luz[i] - medio[i]) * t ** 3)
                                 for i in range(3))
        rayos = Image.new("L", (ancho, alto), 0)
        dr = ImageDraw.Draw(rayos)
        for _ in range(7):
            a = rnd.uniform(-0.5, 0.5) + math.pi / 2
            ancho_r = rnd.uniform(0.04, 0.09)
            p1 = (cx + math.cos(a - ancho_r) * 2000, cy + math.sin(a - ancho_r) * 2000)
            p2 = (cx + math.cos(a + ancho_r) * 2000, cy + math.sin(a + ancho_r) * 2000)
            dr.polygon([(cx, cy - alto), p1, p2], fill=rnd.randint(18, 40))
        rayos = rayos.filter(ImageFilter.GaussianBlur(25))
        img = Image.composite(Image.new("RGB", img.size, luz), img, rayos)
        grano = Image.effect_noise((ancho, alto), 40).convert("RGB")
        img = Image.blend(img, ImageChops.overlay(img, grano), 0.25)
        img.save(destino)
        return {"proveedor": self.nombre, "coste": 0, "unidad": "créditos", "detalle": "fondo generado en local"}


class OpenSpeaker:
    """Imagen 3 vía OpenSpeaker. Endpoints vistos el 2026-12-01: GET /v3/image/models, POST /v3/image/price
    (gratis) y POST /v3/image/generate (asíncrono, task_id -> GET /v1/task/{id})."""
    nombre, de_pago = "openspeaker", True
    modelo, resolucion = "image-v3", "1K"

    @property
    def coste_estimado(self) -> str:
        return "550 créditos de OpenSpeaker por imagen (Imagen 3, 1K)"

    def _cliente(self):
        from pipeline.voz.openspeaker import ClienteOpenSpeaker
        return ClienteOpenSpeaker()

    def precio(self, aspecto: str = "16:9") -> int | None:
        r = self._cliente()._peticion("POST", "/v3/image/price", {"model_id": self.modelo, "prompt": "x",
                                                                  "aspect_ratio": aspecto, "resolution": self.resolucion,
                                                                  "generations": 1})
        return r.get("credits")

    def generar(self, prompt: str, destino: Path, aspecto: str = "16:9") -> dict:
        c = self._cliente()
        antes = c.creditos()
        r = c._peticion("POST", "/v3/image/generate", {"model_id": self.modelo, "prompt": prompt,
                                                        "aspect_ratio": aspecto, "resolution": self.resolucion,
                                                        "generations": 1})
        task_id = r.get("task_id") or (r.get("data") or {}).get("task_id")
        url = _buscar_url_imagen(r)
        if not url:
            if not task_id:
                raise ErrorMiniatura(f"OpenSpeaker no ha devuelto task_id ni imagen: {str(r)[:300]}")
            tarea = c.esperar(task_id, limite_s=300)
            url = _buscar_url_imagen(tarea)
            if not url:
                raise ErrorMiniatura(f"La tarea {task_id} ha terminado sin URL de imagen: {str(tarea)[:300]}")
        _descargar(url, destino)
        despues = c.creditos()
        gastado = antes - despues if antes is not None and despues is not None else None
        return {"proveedor": self.nombre, "coste": gastado, "unidad": "créditos", "task_id": task_id,
                "creditos_antes": antes, "creditos_despues": despues}


def _buscar_url_imagen(obj) -> str | None:
    if isinstance(obj, str):
        base = obj.split("?")[0].lower()
        return obj if obj.startswith("http") and base.endswith((".png", ".jpg", ".jpeg", ".webp")) else None
    if isinstance(obj, dict):
        for k in ("image_url", "url", "output_url"):
            if isinstance(obj.get(k), str) and obj[k].startswith("http"):
                return obj[k]
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            u = _buscar_url_imagen(v)
            if u:
                return u
    return None


class Gemini:
    nombre, de_pago = "gemini", True
    coste_estimado = "~0,04 USD por imagen (gemini-2.5-flash-image, Google AI Studio, facturación aparte del plan AI Plus)"

    def generar(self, prompt: str, destino: Path, aspecto: str = "16:9") -> dict:
        modelo = os.getenv("GEMINI_IMAGE_MODEL") or "gemini-2.5-flash-image"
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent"
        r = _http(url, {"contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspecto}}},
                  {"x-goog-api-key": clave("GEMINI_API_KEY")})
        for parte in ((r.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []:
            datos = (parte.get("inlineData") or parte.get("inline_data") or {}).get("data")
            if datos:
                destino.write_bytes(base64.b64decode(datos))
                return {"proveedor": self.nombre, "coste": 0.039, "unidad": "USD (estimado)", "modelo": modelo}
        raise ErrorMiniatura(f"Gemini no ha devuelto imagen: {str(r)[:300]}")


class Fal:
    nombre, de_pago = "fal", True
    coste_estimado = "~0,003 USD por imagen (FLUX schnell en fal.ai)"

    def generar(self, prompt: str, destino: Path, aspecto: str = "16:9") -> dict:
        tam = {"16:9": "landscape_16_9", "9:16": "portrait_16_9", "1:1": "square_hd"}.get(aspecto, "landscape_16_9")
        r = _http("https://fal.run/fal-ai/flux/schnell", {"prompt": prompt, "image_size": tam, "num_images": 1},
                  {"Authorization": f"Key {clave('FAL_KEY')}"})
        url = ((r.get("images") or [{}])[0]).get("url")
        if not url:
            raise ErrorMiniatura(f"fal.ai no ha devuelto imagen: {str(r)[:300]}")
        _descargar(url, destino)
        return {"proveedor": self.nombre, "coste": 0.003, "unidad": "USD (estimado)"}


class Grok:
    """Grok Imagine (xAI): POST https://api.x.ai/v1/images/generations, compatible con la API de OpenAI."""
    nombre, de_pago = "grok", True
    PRECIOS = {"grok-imagine-image-2.0": 0.04, "grok-imagine-image": 0.02}

    @property
    def modelo(self) -> str:
        return os.getenv("GROK_IMAGE_MODEL") or "grok-imagine-image-2.0"

    @property
    def coste_estimado(self) -> str:
        return f"~{self.PRECIOS.get(self.modelo, 0.04):.2f} USD por imagen ({self.modelo}, 1K, xAI)"

    def generar(self, prompt: str, destino: Path, aspecto: str = "16:9") -> dict:
        r = _http("https://api.x.ai/v1/images/generations",
                  {"model": self.modelo, "prompt": prompt, "n": 1, "aspect_ratio": aspecto, "resolution": "1k",
                   "response_format": "b64_json"},
                  {"Authorization": f"Bearer {clave('XAI_API_KEY')}"})
        dato = (r.get("data") or [{}])[0]
        if dato.get("b64_json"):
            destino.write_bytes(base64.b64decode(dato["b64_json"]))
        elif dato.get("url"):
            _descargar(dato["url"], destino)
        else:
            raise ErrorMiniatura(f"Grok Imagine no ha devuelto imagen: {str(r)[:300]}")
        if dato.get("respect_moderation") is False:
            raise ErrorMiniatura("Grok Imagine ha filtrado la imagen por moderación: cambia el prompt")
        return {"proveedor": self.nombre, "coste": self.PRECIOS.get(self.modelo), "unidad": "USD (precio de lista)",
                "modelo": r.get("model") or self.modelo, "prompt_revisado": dato.get("revised_prompt")}


class LimiteChatGPT(ErrorMiniatura, PausaCuota):
    """Se ha llegado al límite de uso de la suscripción de ChatGPT: se PAUSA y se reanuda luego."""

    def __init__(self, mensaje: str, reanudar_en: float | None = None):
        PausaCuota.__init__(self, mensaje, "chatgpt", reanudar_en)


LIMITE_CHATGPT_RE = re.compile(r"usage limit|rate limit|too many requests|\b429\b|try again (in|at)|limit reached", re.I)
SESION_CHATGPT_RE = re.compile(r"not logged in|log ?in|unauthori[sz]ed|\b401\b|auth", re.I)


class ChatGPT:
    """Imagen con la herramienta integrada de ChatGPT a través de `codex exec`, con la sesión de la suscripción
    de ChatGPT de Sergi (no hace falta OPENAI_API_KEY). La sesión vive en CODEX_HOME (en esta caja,
    /home/box/.codex-cuentas/cuenta1; el auth.json de ahí no se lee nunca). Se le pide guardar cada imagen con un
    nombre fijo en una carpeta temporal; Codex deja además copia en $CODEX_HOME/generated_images/.
    generar_lote hace 2-3 imágenes por llamada (menos arranques, mismo límite de uso)."""
    nombre, de_pago = "chatgpt", False
    coste_estimado = "0 extra (incluido en la suscripción de ChatGPT; cuenta en sus límites de uso)"
    TIMEOUT_S = 2400

    def ruta(self) -> str:
        r = os.getenv("CODEX_CLI_PATH") or shutil.which("codex") or str(Path.home() / ".local/bin/codex")
        if not Path(r).exists():
            raise ErrorMiniatura("No está instalado el CLI de Codex (npm install -g @openai/codex).")
        return r

    @staticmethod
    def entorno() -> dict:
        env = dict(os.environ)
        home = os.getenv("CODEX_HOME") or str(Path.home() / ".codex-cuentas" / "cuenta1")
        if not Path(home).exists():
            home = str(Path.home() / ".codex")
        env["CODEX_HOME"] = home
        return env

    def comprobar_sesion(self) -> None:
        r = subprocess.run([self.ruta(), "login", "status"], capture_output=True, text=True, timeout=30,
                           stdin=subprocess.DEVNULL, env=self.entorno())
        texto = (r.stdout + r.stderr).strip()
        if r.returncode != 0 or "not logged in" in texto.lower():
            raise ErrorMiniatura("Codex no tiene sesión de ChatGPT en CODEX_HOME. Pon en .env el CODEX_HOME donde está "
                                 "la sesión, o iníciala una vez con «codex login --device-auth».")

    @staticmethod
    def _carpeta_imagenes(env: dict | None = None) -> Path:
        return Path((env or os.environ).get("CODEX_HOME") or Path.home() / ".codex") / "generated_images"

    def generar(self, prompt: str, destino: Path, aspecto: str = "16:9") -> dict:
        info = self.generar_lote([(prompt, destino)], aspecto)[0]
        if info.get("error"):
            raise ErrorMiniatura(info["error"])
        return info

    def generar_lote(self, trabajos: list[tuple[str, Path]], aspecto: str = "16:9") -> list[dict]:
        """trabajos = [(prompt, destino), …]. Una sola llamada a Codex. Devuelve un dict por imagen
        ({"error": …} si esa no ha salido). Lanza LimiteChatGPT si salta el límite de uso.
        Ocupa un hueco de agente (AGENTES_MAX_PARALELO) mientras trabaja Codex."""
        self.comprobar_sesion()
        with agentes.agente("codex", f"ChatGPT: {len(trabajos)} imagen(es)"):
            return self._generar_lote(trabajos, aspecto)

    def _generar_lote(self, trabajos: list[tuple[str, Path]], aspecto: str) -> list[dict]:
        env = self.entorno()
        tam = {"16:9": "1536x1024 landscape (16:9 framing)", "9:16": "1024x1536 portrait",
               "1:1": "1024x1024"}.get(aspecto, "1536x1024 landscape")
        inicio = time.time()
        with tempfile.TemporaryDirectory(prefix="miniatura_chatgpt_") as tmp:
            nombres = [f"img_{k + 1:02d}.png" for k in range(len(trabajos))]
            partes = [f"Use your image generation tool to create {len(trabajos)} separate image(s), size {tam}, "
                      "and save each one in the current directory with the exact file name given. "
                      "Generate them exactly as described; do not add any text to the images.\n"]
            for nombre_f, (prompt, _) in zip(nombres, trabajos):
                partes.append(f"- {nombre_f}: {prompt}")
            partes.append("\nDo not create or modify any other file. When done, reply only with the saved file names.")
            fragmentos.anotar_llamada("codex", "", "\n".join(partes))
            ultimo = Path(tmp) / "last_message.txt"
            cmd = [self.ruta(), "exec", "--json", "-m", os.getenv("CODEX_MODEL") or "gpt-6.1-sol",
                   "-c", f"model_reasoning_effort={os.getenv('CODEX_EFFORT') or 'medium'}",
                   "-c", 'approval_policy="never"', "-s", "workspace-write", "--skip-git-repo-check",
                   "-C", tmp, "-o", str(ultimo), "-"]
            try:
                r = subprocess.run(cmd, input="\n".join(partes), capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=self.TIMEOUT_S, env=env)
            except subprocess.TimeoutExpired as e:
                raise ErrorMiniatura(f"ChatGPT (Codex) no ha terminado en {self.TIMEOUT_S} s") from e
            texto = ((r.stderr or "") + "\n" + (r.stdout or ""))[-4000:]
            hechas = [Path(tmp) / n for n in nombres]
            if r.returncode != 0 or not any(p.exists() for p in hechas):
                if LIMITE_CHATGPT_RE.search(texto):
                    raise LimiteChatGPT("Se ha alcanzado el límite de uso de la suscripción de ChatGPT. No se reintenta: "
                                        "vuelve a lanzarlo cuando se reinicie (lo ya hecho se reutiliza). "
                                        f"Detalle: {texto[-300:].strip()}", reanudar_en=reanudar_de_texto(texto))
                if r.returncode != 0 and re.search(r"not logged in|unauthori[sz]ed|\b401\b", texto, re.I):
                    raise ErrorMiniatura("Codex no tiene sesión válida de ChatGPT. Detalle: " + texto[-300:].strip())
                if r.returncode != 0:
                    raise ErrorMiniatura(f"Fallo de Codex (código {r.returncode}): {texto[-300:].strip()}")
            infos = []
            for p, (_, destino) in zip(hechas, trabajos):
                if p.exists():
                    shutil.copyfile(p, destino)
                    infos.append({"proveedor": self.nombre, "coste": 0, "unidad": "incluido en la suscripción de ChatGPT",
                                  "duracion_s": round(time.time() - inicio, 1)})
                else:
                    infos.append({"error": "Codex no ha guardado esta imagen. Respuesta: "
                                  + (ultimo.read_text(encoding="utf-8")[:200] if ultimo.exists() else texto[-200:])})
        return infos


class FondoPendiente(ErrorMiniatura):
    """El fondo de un proveedor manual todavía no se ha dejado en la carpeta de importación."""


class Manual:
    """Importación manual: fondos hechos fuera (p. ej. Nano Banana Lite en Flow, desde el navegador) y dejados en
    una carpeta como fondo_XX.png/.jpg/.webp (XX = número de la idea). Carpeta: MINIATURA_MANUAL_DIR o, si no,
    <carpeta de variantes>/importar/. Sin API ni coste. Si se cambia un fondo importado, rehacer con --forzar."""
    nombre, de_pago = "manual", False
    coste_estimado = "0 (fondos importados a mano)"
    archivo_prompts = "prompts_manual.md"

    def generar(self, prompt: str, destino: Path, aspecto: str = "16:9") -> dict:
        m = re.search(r"(\d+)", destino.stem)
        base = f"fondo_{int(m.group(1)):02d}" if m else "fondo_principal"  # sin número: miniatura principal
        carpeta = Path(os.getenv("MINIATURA_MANUAL_DIR") or destino.parent / "importar")
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            origen = carpeta / f"{base}{ext}"
            if origen.exists():
                shutil.copyfile(origen, destino)
                return {"proveedor": self.nombre, "coste": 0, "unidad": "importado a mano", "origen": str(origen)}
        raise FondoPendiente(f"Falta el fondo {base}.png en {carpeta}")


class NanoBananaFlow(Manual):
    """Nano Banana Lite en Google Flow (navegador, plan de Sergi, 0 puntos): se importa a mano."""
    nombre, carpeta = "nanobanana_flow", "nanobanana"  # -> 05_miniatura/variantes_nanobanana/
    archivo_prompts = "prompts_nanobanana.md"


class GrokImagineWeb(Manual):
    """Grok Imagine en la web/app de Grok (incluido en la suscripción mensual de Sergi, sin API): se importa a mano.
    La API de pago (proveedor «grok») queda como alternativa por script."""
    nombre, carpeta = "grok_imagine_web", "grok_web"  # -> 05_miniatura/variantes_grok_web/
    coste_estimado = "0 (Grok Imagine en la web, incluido en la suscripción; importado a mano)"
    archivo_prompts = "prompts_grok.md"
    coste_estimado = "0 (Nano Banana Lite en Flow, importado a mano)"


PROVEEDORES = {"manual": Manual, "nanobanana_flow": NanoBananaFlow, "grok_imagine_web": GrokImagineWeb, "local": Local, "openspeaker": OpenSpeaker, "gemini": Gemini, "fal": Fal, "grok": Grok,
               "chatgpt": ChatGPT}


def obtener(nombre: str | None):
    nombre = (nombre or "local").strip().lower()
    if nombre not in PROVEEDORES:
        raise ErrorMiniatura(f"Proveedor de miniatura «{nombre}» desconocido. Hay: {', '.join(PROVEEDORES)}")
    return PROVEEDORES[nombre]()
