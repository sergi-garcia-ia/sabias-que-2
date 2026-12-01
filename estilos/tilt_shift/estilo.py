"""Estilo «tilt_shift». Cumple la interfaz de estilos/base.py.

De momento es un estilo VISUAL guardado (visual.yaml: prompt base, notas, proveedor y referencias) para generar
las imágenes de las escenas y las miniaturas; el montaje del vídeo con él se implementará con el render.
"""
from estilos.base import EntradaEstilo, SalidaEstilo


def generar(entrada: EntradaEstilo) -> SalidaEstilo:
    raise NotImplementedError("El montaje del vídeo con el estilo «tilt_shift» aún no está implementado; "
                              "su estilo visual está en estilos/tilt_shift/visual.yaml")
