"""Planos ESPECIALES del estilo stickman: los que no encajan en ningún tipo del catálogo (biblioteca/tipos_plano.yaml).

Cada módulo `motor/especiales/<modulo>.py` define `plano(fila, ctx) -> dict`, que recibe la fila de la tabla y
`ctx = {"plano": borrador, "indice": índice de la biblioteca, "cfg": estilo.yaml}` y devuelve el plano del render
(mismo formato que plan.json). La fila lo pide con `tipo=especial; modulo=<modulo>`. Escribir código aquí es la
excepción (regla de Sergi): si un especial se repite, conviértelo en un tipo del catálogo.
"""
