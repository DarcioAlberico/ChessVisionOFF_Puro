"""Quando duas caixas da mesma página são o mesmo diagrama. Puro, e um lugar só.

O corte é o da suíte (`caissa.ocr.diagram_decisions.IOU_FLOOR` e `caissa.export.page_texts`): os dois
programas têm de concordar sobre de que diagrama se fala.
"""

from __future__ import annotations

from collections.abc import Sequence

__all__ = ["MESMO_LUGAR", "sobreposicao"]

MESMO_LUGAR = 0.5
"""A sobreposição a partir da qual duas caixas são o mesmo diagrama."""


def sobreposicao(a: Sequence[float], b: Sequence[float]) -> float:
    """A interseção sobre a união de duas caixas `(x0, y0, x1, y1)`; 0 quando não se tocam ou não têm área."""
    largura = min(a[2], b[2]) - max(a[0], b[0])
    altura = min(a[3], b[3]) - max(a[1], b[1])
    if largura <= 0 or altura <= 0:
        return 0.0
    comum = largura * altura
    return comum / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - comum)
