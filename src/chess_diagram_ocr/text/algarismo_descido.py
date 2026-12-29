"""O `8` e o `9` que descem da linha dentro de uma palavra: `Krie8e`, `Köni9sflügel`, `imp9rtant`.

O algarismo assenta na linha de base. A caixa que desce 0,3 da altura-de-x ou mais, no meio de letras, é outra coisa
(2026-12-27, 54 caixas em 276 folhas):

- **o `g`** itálico ou sem serifa, sozinho (`Kriege`) ou com o vizinho (`logisch`, `strategical`);
- **o `o`, o `s` ou o `e`** ao lado de um `g` ou `p`: o corte deixou na caixa um pedaço da perna do vizinho, e a letra
  aparece quando a tinta se relê justa (`important`, `postulate`).

O `8` de `Sg8` também sai com a perna do `g`, e é algarismo: o que tem forma de lance não se examina. O `9` de estilo
antigo desce por desenho, e nele o modelo não hesita (`CERTEZA_DO_ALGARISMO`).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence

import numpy as np

from .boxes import Caixa
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""`False` devolve a leitura de antes."""

DESCIDA = 0.3
"""Em alturas-de-x, abaixo da linha de base. O `g` desce de 0,39 a 0,69."""

CERTEZA_DO_ALGARISMO = 0.95
"""A partir daqui o modelo não hesita, e o algarismo fica."""

LARGURA_DE_UMA = 1.25
"""Em alturas-de-x. Acima disto a caixa tem duas letras."""

CERTEZA = 0.85
"""Probabilidade dos pedaços que dispensa o dicionário."""

DO_G = 0.1
"""Probabilidade do `g` que dispensa o dicionário, na caixa de uma letra. No algarismo impresso ela não chega a 0,04."""

DE_LETRA = 0.3
"""O mesmo, para qualquer outra letra."""

PARA_O_DICIONARIO = 0.03
"""Probabilidade que a letra precisa ter para o dicionário a considerar."""

LETRAS_EM_VOLTA = 2
"""Abaixo disto não é palavra: `(8.` viraria `(a.`, que o dicionário tem. O par pede uma a mais."""

MINUSCULAS = 3
"""Letras minúsculas em volta, sem as quais só o dicionário troca."""

PARES = ("ag", "eg", "rg", "ng", "ug", "ig", "ga", "ge", "gi", "gs", "gu", "sy")
"""O que a caixa de duas letras pode ser quando os pedaços não dizem. Só vale se uma delas, e uma só, der palavra."""

_LANCE = re.compile(r"\W*(\d+\.*)?[A-Z♔♕♖♗♘♙]?[a-h]?[1-8]?[-—–x×X:]?[a-h][1-8]\W*")
_DE_ALGARISMO = frozenset({"8", "9", "f8"})


def corrigir(
    lidos: Sequence[tuple[str, float]],
    probs: np.ndarray,
    caixas: Sequence[Caixa],
    idx_to_char: Mapping[int, str],
    binaria: np.ndarray,
    lexico: frozenset[str],
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """Troca pela letra (ou pelas duas) o algarismo que desce da linha dentro da palavra."""
    saida = list(lidos)
    if not LIGADO or not xh or not len(lidos) == len(caixas) == len(probs):
        return saida
    if not any(char in _DE_ALGARISMO for char, _ in lidos):
        return saida

    from .dicionario import palavras
    from .figurina_em_palavra import leituras_da_caixa

    base = float(np.median([c.y2 for c in caixas]))
    for inicio, fim in palavras(caixas, lidos):
        for k in range(inicio, fim):
            char, certeza = saida[k]
            if char not in _DE_ALGARISMO or certeza >= CERTEZA_DO_ALGARISMO or caixas[k].y2 - base < DESCIDA * xh:
                continue
            antes, depois = ("".join(c for c, _ in p) for p in (saida[inicio:k], saida[k + 1 : fim]))
            if _LANCE.fullmatch(f"{antes}{char}{depois}"):
                continue
            quantas = 1 if caixas[k].largura <= LARGURA_DE_UMA * xh else 2
            pedacos = [
                (p, t)
                for p, t in leituras_da_caixa(caixas[k], binaria, ler_pedacos, xh=xh, abre_a_palavra=k == inicio)
                if len(t) == quantas and t.isalpha() and t.islower()
            ]
            do_modelo = sorted(
                ((float(probs[k][i]), c) for i, c in idx_to_char.items() if len(c) == 1 and c.isalpha() and c.islower()), reverse=True
            )
            nova = _escolher(antes, depois, pedacos, do_modelo if quantas == 1 else [], lexico)
            if nova is not None:
                saida[k] = (nova[1], nova[0])
    return saida


def _escolher(
    antes: str, depois: str, pedacos: Sequence[tuple[float, str]], do_modelo: Sequence[tuple[float, str]], lexico: frozenset[str]
) -> tuple[float, str] | None:
    """`(certeza, letras)`, ou `None` para deixar o algarismo. `do_modelo` vazio quer dizer caixa de duas letras."""

    def existe(letras: str) -> bool:
        # O `l` sai `1` nestes livros, e `um_em_palavra` roda depois.
        return conhecida_ou_curta(f"{antes}{letras}{depois}".replace("1", "l"), lexico)

    em_volta = sum(c.isalpha() for c in antes + depois)
    if em_volta < LETRAS_EM_VOLTA:
        return None
    if lexico:
        for p, t in (*pedacos, *((p, c) for p, c in do_modelo if p >= PARA_O_DICIONARIO or c == "g")):
            if existe(t):
                return (max(p, 0.5), t)
        if not do_modelo and em_volta > LETRAS_EM_VOLTA:
            possiveis = [t for t in PARES if existe(t)]
            if len(possiveis) == 1:
                return (0.5, possiveis[0])
    if sum(c.islower() for c in antes + depois) < MINUSCULAS:
        return None
    if pedacos and pedacos[0][0] >= CERTEZA:
        return pedacos[0]
    do_g = next((p for p, c in do_modelo if c == "g"), 0.0)
    if do_g >= DO_G:
        return (do_g, "g")
    return do_modelo[0] if do_modelo and do_modelo[0][0] >= DE_LETRA else None


__all__ = ["CERTEZA", "CERTEZA_DO_ALGARISMO", "DESCIDA", "DE_LETRA", "DO_G", "LARGURA_DE_UMA", "LETRAS_EM_VOLTA", "LIGADO", "PARES", "corrigir"]
