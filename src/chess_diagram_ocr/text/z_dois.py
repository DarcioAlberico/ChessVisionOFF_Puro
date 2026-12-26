"""O `z` que o modelo lê como `2`: `schwar2e`, `2um`, `2ou`, `hori2on`.

Esticados para 32x32, os dois são a mesma barra inclinada entre dois traços deitados, e **o tamanho os separa**: o
algarismo tem de 1,25 a 1,6 alturas-de-x, e o `z` tem uma. Só o algarismo de estilo antigo (Bachmann, a notação do
Capablanca) é baixo também, e nele o modelo não hesita: a probabilidade do `z` não passa de 0,005, e no `z` lido `2` ela
vai de 0,044 a 0,5 (2026-12-26, 176 folhas de 23 livros).

O `z` alto também existe, no negrito do Euwe (`beset2en`, `Nim2o`), e aí quem responde é o dicionário: a troca pede
letra dos dois lados e palavra conhecida. O número solto e o lance (`Lb2`, `a2xb3`, `2a4`) ficam como estão.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

import numpy as np

from .boxes import Caixa
from .lexico import conhecida
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""`False` devolve a leitura de antes."""

ALTURA_BAIXA = 1.2
"""Em alturas-de-x. O `z` lido `2` vai de 0,8 a 1,2; o algarismo comum começa em 1,24."""

ALTURA_MAXIMA = 1.6
"""O `z` alto, que só o dicionário aceita."""

HESITACAO = 0.04
"""Probabilidade que o modelo dá ao `z` (ou `Z`) na caixa baixa que é `z`."""

LARGURA = (0.6, 1.2)
"""Em alturas-de-x. Mais estreito que isto é letra gótica (Bachmann) ou mancha."""

MIN_LETRAS = 3
"""Quantas letras a palavra do `z` alto tem além dele."""

_CASA = re.compile(r"[-x:]?[a-h][1-8](?![a-z])")


def corrigir(
    lidos: Sequence[tuple[str, float]],
    probs: np.ndarray,
    caixas: Sequence[Caixa],
    idx_to_char: Mapping[int, str],
    lexico: frozenset[str],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """Troca por `z` o `2` que está numa palavra e tem a altura dela."""
    saida = list(lidos)
    if not LIGADO or not xh or not len(lidos) == len(caixas) == len(probs) or not any(c == "2" for c, _ in lidos):
        return saida

    from .dicionario import palavras

    classes = [i for i, c in idx_to_char.items() if c in ("z", "Z")]
    for inicio, fim in palavras(caixas, lidos):
        for k in range(inicio, fim):
            if saida[k][0] != "2" or not LARGURA[0] * xh <= caixas[k].largura <= LARGURA[1] * xh:
                continue
            antes, depois = ("".join(c for c, _ in p) for p in (saida[inicio:k], saida[k + 1 : fim]))
            hesitacao = float(probs[k][classes].sum())
            if caixas[k].altura <= ALTURA_BAIXA * xh and hesitacao >= HESITACAO:
                troca = _em_palavra(antes, depois) and (not _cabe_um_lance(antes, depois) or _existe(antes, depois, lexico))
            else:
                troca = caixas[k].altura <= ALTURA_MAXIMA * xh and _so_letras(antes, depois) and _existe(antes, depois, lexico)
            if troca:
                saida[k] = ("z", max(hesitacao, 1.0 - saida[k][1]))
    return saida


def _em_palavra(antes: str, depois: str) -> bool:
    """Encosta numa letra, e nunca num algarismo, numa palavra que tem minúscula?"""
    vizinhos = antes[-1:] + depois[:1]
    return any(c.isalpha() for c in vizinhos) and not any(c.isdigit() for c in vizinhos) and (antes + depois) != (antes + depois).upper()


def _cabe_um_lance(antes: str, depois: str) -> bool:
    """`Lb2`, `a2xb3`, `2a4`: a coluna antes, sem palavra depois, ou uma casa depois?"""
    return bool(_CASA.match(depois)) or (bool(_CASA.fullmatch(antes[-1:] + "2")) and not depois[:1].isalpha())


def _so_letras(antes: str, depois: str) -> bool:
    return antes.isalpha() and depois[:1].islower() and len(antes) + sum(c.isalpha() for c in depois) >= MIN_LETRAS


def _existe(antes: str, depois: str, lexico: frozenset[str]) -> bool:
    palavra = f"{antes}z{depois}"
    return conhecida(palavra, lexico) or conhecida_ou_curta(palavra, lexico)


__all__ = ["ALTURA_BAIXA", "ALTURA_MAXIMA", "HESITACAO", "LARGURA", "LIGADO", "MIN_LETRAS", "corrigir"]
