"""Avisos a Sergi cuando algo falla: siempre por pantalla y, si está configurado, por WhatsApp
con CallMeBot (CALLMEBOT_PHONE y CALLMEBOT_API_KEY en .env). Nunca se imprime la clave."""
from __future__ import annotations

import os
import sys
import urllib.parse
import urllib.request


def enviar_whatsapp(mensaje: str) -> str:
    telefono = os.getenv("CALLMEBOT_PHONE")
    apikey = os.getenv("CALLMEBOT_API_KEY") or os.getenv("CALLMEBOT_APIKEY")
    if not telefono or not apikey:
        return "WhatsApp no configurado (faltan CALLMEBOT_PHONE / CALLMEBOT_API_KEY en .env)"
    url = "https://api.callmebot.com/whatsapp.php?" + urllib.parse.urlencode(
        {"phone": telefono, "text": mensaje[:900], "apikey": apikey})
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return f"WhatsApp enviado (HTTP {r.status})"
    except Exception as e:  # el aviso nunca debe romper el programa
        return f"No se ha podido enviar el WhatsApp ({type(e).__name__})"


def avisar(mensaje: str, whatsapp: bool = True) -> str:
    print(f"\n*** AVISO ***\n{mensaje}\n", file=sys.stderr, flush=True)
    return enviar_whatsapp(mensaje) if whatsapp else "WhatsApp desactivado"
