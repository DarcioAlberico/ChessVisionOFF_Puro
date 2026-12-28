"""O `t` em cruz, de haste reta, que o modelo lê como `f`, `✝` ou `+`.

`haf`, `mif`, `erwähnf`, `da✝a`: no Gunderam, em letra sem serifa, o `t` é uma haste reta com uma barra, sem a curva do
pé. O modelo aprendeu o `t` de pé curvo, e no lugar dele escreve o `f`, que tem a mesma barra, ou o sinal de xeque.

**O `f` tem um gancho no alto, à direita da haste, e o `t` não tem nada ali.** Com 0 no papel e 1 na tinta cheia, esse
canto fica até 0,33 no `t` e de 0,6 para cima no `f`. A haste tem de estar no meio da caixa, porque o `f` colado ao `i`
leva a medida para a haste do vizinho. O alto quase limpo só vale na linha que tem outro `t` destes, ou se a palavra
com ele está no dicionário: o `faalt` borrado do Kmoch chega a 0,38. O `t` que o modelo já leu conta, se não tem pé.

**O lance fica como está**: não há `t` nele, e um `f` apagado de scan perde o gancho (`Tf3`, no Bachmann). O sinal de
xeque só troca dentro de palavra, e no fim dela só se a palavra com `t` está no dicionário.
"""

from __future__ import annotations

from collections.abc import Sequence

import cv2
import numpy as np

from .boxes import Caixa
from .lexico import conhecida
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""`False` devolve a leitura de antes."""

GANCHO = 0.4
"""Tinta no alto, à direita da haste: abaixo disto não há gancho."""

LIMPO = 0.35
"""O mesmo, para o `t` que não tem outro na linha nem palavra no dicionário."""

PE = 0.4
"""Tinta no pé, à direita da haste: o `t` comum tem ali a curva, e não diz que o livro usa a cruz."""

BARRA = 0.6
"""Tinta média da linha da barra. Sem ela é um `l`."""

HASTE = (0.3, 0.7)
"""Onde fica a haste, em larguras da caixa."""

LARGURA = (0.4, 0.8)
"""Em alturas-de-x."""

ALTURA = (1.1, 1.5)
"""Em alturas-de-x: o `t` é mais baixo que o `f`, que vai de 1,4 a 1,6."""

CRUZES = "✝†+"
"""Os sinais que o modelo escreve no lugar dele."""

_LARGURA = 20
_ALTURA = 30


def alto_e_pe(cinza: np.ndarray) -> tuple[float, float]:
    """A tinta ao lado da haste, no alto e no pé; 1 se não há haste no meio ou barra. `cinza` é escuro na tinta."""
    if cinza.size == 0:
        return 1.0, 1.0
    tinta = 255.0 - cinza.astype(np.float32)
    papel, cheia = (float(v) for v in np.percentile(tinta, (5, 95)))
    if cheia - papel < 1.0:
        return 1.0, 1.0
    modo = cv2.INTER_AREA if cinza.shape[0] > _ALTURA else cv2.INTER_LINEAR
    folha = cv2.resize(np.clip((tinta - papel) / (cheia - papel), 0.0, 1.0), (_LARGURA, _ALTURA), interpolation=modo)
    haste = int(folha[18:28].mean(axis=0).argmax())
    if not HASTE[0] * _LARGURA <= haste <= HASTE[1] * _LARGURA or float(folha[6:18].mean(axis=1).max()) < BARRA:
        return 1.0, 1.0
    direita, esquerda = folha[:, haste + 5 :].mean(axis=1), folha[:, : haste - 4].mean(axis=1)
    return max(float(direita[:6].max()), float(esquerda[:6].max())), float(direita[-5:].max())


def corrigir(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    cinza: np.ndarray,
    lexico: frozenset[str],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """Troca por `t` o `f` sem gancho e a cruz dentro de palavra."""
    saida = list(lidos)
    if not LIGADO or not lidos or not xh or len(lidos) != len(caixas):
        return saida

    from .dicionario import palavras

    altos: dict[int, float] = {}
    outros = 0
    for k, (char, _confianca) in enumerate(lidos):
        if len(char) != 1 or char not in "tf" + CRUZES or not LARGURA[0] * xh <= caixas[k].largura <= LARGURA[1] * xh:
            continue
        if ALTURA[0] * xh <= caixas[k].altura <= ALTURA[1] * xh:
            alto, pe = alto_e_pe(caixas[k].recortar(cinza))
            if char == "t":
                outros += alto < GANCHO and pe < PE
            elif alto < GANCHO:
                altos[k] = alto
    if not altos:
        return saida
    for inicio, fim in palavras(caixas, lidos):
        chars = [c for c, _ in saida[inicio:fim]]
        for k in (a for a in altos if inicio <= a < fim):
            if _pode(chars, k - inicio, lexico, certo=altos[k] < LIMPO or outros + len(altos) > 1):
                saida[k] = ("t", saida[k][1])
                chars[k - inicio] = "t"
    return saida


def _pode(chars: Sequence[str], k: int, lexico: frozenset[str], *, certo: bool) -> bool:
    """A letra `k` cabe como `t`: tem uma minúscula ao lado, e não é um lance. A palavra que o `f` já fazia só muda com a medida certa."""
    antes, depois = "".join(chars[:k]), "".join(chars[k + 1 :])
    if depois[:1].isdigit() or not (antes[-1:].islower() or depois[:1].islower()):
        return False
    ja_existe = chars[k] == "f" and _existe(f"{antes}f{depois}", lexico)
    if _existe(f"{antes}t{depois}", lexico):
        return certo or not ja_existe  # `if` e `it`, `life` e `lite`: as duas existem, e quem decide é a imagem
    if not certo:
        return False
    if chars[k] == "f":
        return not ja_existe
    return antes[-1:].islower() and depois[:1].islower()


def _existe(palavra: str, lexico: frozenset[str]) -> bool:
    return conhecida(palavra, lexico) or conhecida_ou_curta(palavra, lexico)


__all__ = ["CRUZES", "GANCHO", "LIGADO", "alto_e_pe", "corrigir"]
