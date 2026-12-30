"""O pedaço de uma caixa partida que ficou com a altura da caixa inteira: `Sdiwarz`, `dodi`, `SChwan`.

`colados.partir` corta a caixa larga demais na vertical e não apara os pedaços, e o vazio que sobra em cima engana quem
os lê. São dois erros, e o mesmo vazio desfaz os dois (2026-12-27, 100 folhas de 16 livros):

- **o `ch` ligado** (*Euwe/Kramer*, em que as duas letras são impressas encostadas): o corte cai depois da haste do
  `h`. O `c` com a haste é um `d`, e o arco que sobra, com o vazio em cima, um `i`. Falta-lhe o pingo;
- **a minúscula depois da maiúscula** (Brinckmann): o `c` colado ao `S` tem a altura do `S` na caixa, e
  `caixa_alta.decidir` o fazia `C`.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from .boxes import Caixa
from .caixa_alta import AMBIGUAS
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""`False` devolve a leitura de antes."""

ARCO = "i1lI"
"""O que o arco do `h` parece."""

ALTURA_BAIXA = 1.2
"""Em alturas-de-x: até aqui a tinta é de letra baixa. O pingo do `i` e a haste passam de 1,3."""

BORDA = 0.12
"""Fração da largura, de cada lado, que não conta: ali entra a ponta da letra vizinha."""

FAIXA_DO_ARCO = (0.55, 1.2)
"""Em alturas-de-x acima da linha de base: onde o arco do `h` sai da haste. O pé do `d` e o do `i` se tocam embaixo."""


def corrigir(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    lexico: frozenset[str],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """`ch` no lugar do `di` sem pingo, e minúscula no lugar da maiúscula que só tem altura na caixa."""
    saida = list(lidos)
    if not LIGADO or not xh or len(lidos) != len(caixas):
        return saida

    from .dicionario import palavras

    for inicio, fim in palavras(caixas, lidos):
        for k in range(inicio + 1, fim):
            char, conf = saida[k]
            if len(char) != 1 or not _vazia_em_cima(binaria, caixas[k], xh):
                continue
            if char.lower() in AMBIGUAS and char.isupper():
                vizinha = saida[k - 1][0][-1:]
                # O `S` ainda pode estar lido `8`, que `s_oito` só troca depois daqui (`8Chwan`).
                if vizinha.isalpha() or (vizinha == "8" and k + 1 < fim and saida[k + 1][0].islower()):
                    saida[k] = (char.lower(), conf)
            elif char in ARCO and saida[k - 1][0] == "d" and _ligadas(binaria, caixas[k - 1], caixas[k], xh):
                antes, depois = ("".join(c for c, _ in p) for p in (saida[inicio : k - 1], saida[k + 1 : fim]))
                if not (antes[-1:].isalpha() or depois[:1].isalpha()):  # `Td1`, com o `1` baixo, tem o `T`
                    continue
                if char == "1" and not depois[:1].isalpha() and len(antes) <= 2:
                    continue
                if conhecida_ou_curta(f"{antes}di{depois}", lexico) and not conhecida_ou_curta(f"{antes}ch{depois}", lexico):
                    continue  # o pingo que o scan perdeu
                certeza = saida[k - 1][1]
                saida[k - 1], saida[k] = ("c", certeza), ("h", certeza)
    return saida


def _vazia_em_cima(binaria: np.ndarray, caixa: Caixa, xh: float) -> bool:
    """A caixa é alta, e a tinta dela é baixa?"""
    sobra = round(caixa.altura - ALTURA_BAIXA * xh)
    if sobra < 1:
        return False
    borda = max(1, round(BORDA * caixa.largura))
    miolo = caixa.recortar(binaria)[:, borda:-borda] > 0
    return miolo.size > 0 and not miolo[:sobra].any() and bool(miolo.any())


def _ligadas(binaria: np.ndarray, haste: Caixa, arco: Caixa, xh: float) -> bool:
    """O arco sai da haste no alto da letra baixa, sem vão?"""
    if not 0 <= arco.x1 - haste.x2 <= 1:
        return False
    de, ate = (max(0, round(arco.y2 - v * xh)) for v in reversed(FAIXA_DO_ARCO))
    ponte = binaria[de:ate, haste.x2 - 1 : arco.x1 + 1] > 0
    return ponte.size > 0 and bool(ponte.all(axis=1).any())


__all__ = ["ALTURA_BAIXA", "ARCO", "BORDA", "FAIXA_DO_ARCO", "LIGADO", "corrigir"]
