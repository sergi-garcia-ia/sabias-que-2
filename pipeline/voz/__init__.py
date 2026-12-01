"""Paso «audio»: locución con OpenSpeaker (ai33) y control de calidad. Ver README.md."""
from pipeline.voz.locutor import LocucionFallida, estimar, generar_locucion

__all__ = ["generar_locucion", "estimar", "LocucionFallida"]
