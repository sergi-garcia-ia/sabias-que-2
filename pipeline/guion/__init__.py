"""Paso «guion»: genera el guion de cada vídeo con Claude. Ver README.md de esta carpeta."""
from pipeline.guion.claude import ErrorGuion, LimiteClaude
from pipeline.guion.generador import generar_guion

__all__ = ["generar_guion", "ErrorGuion", "LimiteClaude"]
