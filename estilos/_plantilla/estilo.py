"""Plantilla para un estilo nuevo: copia esta carpeta como estilos/<nombre>/ y regístralo en estilos/registro.yaml."""
from estilos.base import EntradaEstilo, SalidaEstilo


def generar(entrada: EntradaEstilo) -> SalidaEstilo:
    video = entrada.carpeta_salida / "video_final.mp4"
    # 1) leer entrada.guion, entrada.audio y entrada.canal
    # 2) montar el vídeo en `video`
    # 3) devolver el vídeo y los archivos de apoyo
    return SalidaEstilo(video=video, apoyo=[])
