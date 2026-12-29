"""O `s`, o `a` e o `S` que o modelo lê como `8`: `8ich`, `h8t`, `8f3`.

Em impressão antiga e encorpada (Brinckmann, Neumann) o miolo da letra se fecha, e esticada para 32x32 ela é um `8`.
Dois sinais a separam do algarismo (2026-12-26, 1.639 oitos em 124 folhas de 16 livros):

- **a altura**: a minúscula tem uma altura-de-x, e o algarismo comum começa em 1,24. O `S` tem a altura do algarismo, e
  por isso só se decide no começo da palavra;
- **a hesitação**: no `8` impresso o modelo não hesita, nem no de estilo antigo, que é baixo (Capablanca, *La casa del
  Ajedrez*). No `S` ele dá ao `s` 0,1 ou mais, e no `a`, que é largo, dá ao `a` de 0,1 a 0,5.

`8f3` por `Sf3` é o ganho que o jogo sente: o cavalo do livro alemão. `Te8`, `18.` e `8th` ficam como estão.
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
"""Em alturas-de-x. A minúscula lida `8` vai de 0,7 a 1,2."""

ALTURA_DO_S = (1.15, 1.7)
"""O `S`, em alturas-de-x. Acima disto a altura-de-x da linha é que saiu pequena."""

LARGURA = (0.43, 1.15)
"""Em alturas-de-x."""

DO_S_MAIUSCULO = 0.1
"""Probabilidade do `s` (ou `S`) a partir da qual o `8` alto que abre a palavra é `S`. No algarismo ela não chega a 0,03."""

DO_A = (0.1, 0.84)
"""O `a`: a probabilidade dele e a largura mínima da caixa. O `s` é mais estreito."""

DO_A_CERTO = 0.2
"""Probabilidade do `a` que dispensa a largura."""

DE_OUTRA = 0.01
"""Probabilidade que outra letra precisa ter para o dicionário a preferir: `hat` por `hst`, `ne` por `ns`."""

HESITACAO = 0.1
"""Soma das letras que basta por si. Abaixo dela, a palavra curta ou com algarismo ao lado pede o dicionário."""

HESITACAO_EM_PALAVRA = 0.03
"""O mesmo, com três letras ou mais em volta."""

LETRAS_DO_LANCE = 3
"""Letras de um lance até a coluna de chegada, no máximo: `Tae8`. Com mais, o `8` final é da palavra (`Kere8`)."""

_CASA = re.compile(r"[-x:]?[a-h][1-8](?![a-z])")
_ATE_A_CHEGADA = re.compile(r"[a-h][1-8]?[-—–x×X:][a-h]$")
"""O fim de `Tf8xe`, `Lb5-e` e `Thdxe`, que passam de `LETRAS_DO_LANCE`."""


def corrigir(
    lidos: Sequence[tuple[str, float]],
    probs: np.ndarray,
    caixas: Sequence[Caixa],
    idx_to_char: Mapping[int, str],
    lexico: frozenset[str],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """Troca por letra o `8` que tem a altura ou a hesitação dela."""
    saida = list(lidos)
    if not LIGADO or not xh or not len(lidos) == len(caixas) == len(probs) or not any(c == "8" for c, _ in lidos):
        return saida

    from .dicionario import palavras

    def classes(quais: str) -> list[int]:
        return [i for i, c in idx_to_char.items() if c in quais]

    do_s, do_a, do_e, letras = classes("sS"), classes("aA"), classes("eE"), [i for i, c in idx_to_char.items() if c.isalpha()]
    for inicio, fim in palavras(caixas, lidos):
        for k in range(inicio, fim):
            if saida[k][0] != "8" or not LARGURA[0] * xh <= caixas[k].largura <= LARGURA[1] * xh:
                continue
            antes, depois = ("".join(c for c, _ in p) for p in (saida[inicio:k], saida[k + 1 : fim]))
            altura, largura = caixas[k].altura / xh, caixas[k].largura / xh
            p_s, p_a, p_e, hesitacao = (float(probs[k][quais].sum()) for quais in (do_s, do_a, do_e, letras))
            nova = None
            if ALTURA_DO_S[0] <= altura <= ALTURA_DO_S[1] and p_s >= DO_S_MAIUSCULO and _abre(antes, depois):
                nova = "S"
            elif altura <= ALTURA_BAIXA:
                letra = "a" if p_a > p_s and (p_a >= DO_A_CERTO or (p_a >= DO_A[0] and largura >= DO_A[1])) else "s"
                if not _existe(antes, letra, depois, lexico):
                    outras = sorted(((p_s, "s"), (p_a, "a"), (p_e, "e")), reverse=True)
                    letra = next((c for p, c in outras if p >= DE_OUTRA and _existe(antes, c, depois, lexico)), letra)
                if _e_letra(antes, letra, depois, hesitacao, lexico):
                    nova = letra
            if nova is not None:
                saida[k] = (nova, max(hesitacao, 1.0 - saida[k][1]))
    return saida


def _abre(antes: str, depois: str) -> bool:
    """O `8` abre uma palavra ou um lance? `Schwarz`, `Sf3`, `16.Sf3`."""
    return not antes[-1:].isalnum() and depois[:1].isalpha()


def _existe(antes: str, letra: str, depois: str, lexico: frozenset[str]) -> bool:
    # O `l` sai `1` nestes livros (`1e8` por `les`), e o vizinho pode ser outro `8` por trocar (`éco88ais`).
    palavra = f"{antes}{letra}{depois}".replace("1", "l").replace("8", "s")
    return conhecida(palavra, lexico) or conhecida_ou_curta(palavra, lexico)


def _e_letra(antes: str, letra: str, depois: str, hesitacao: float, lexico: frozenset[str]) -> bool:
    """O `8` baixo é letra? Quem não hesita só troca por palavra conhecida, e o que tem forma de lance também."""
    em_volta = antes[-1:] + depois[:1]
    if letra == "a" and not antes[-1:].isalnum() and re.match(r"[1-8](?!\d)", depois):
        return hesitacao >= HESITACAO  # `87—a6` por `a7—a6`
    if not any(c.isalpha() for c in em_volta) or _CASA.match(depois):
        return False
    if _existe(antes, letra, depois, lexico):
        return True
    curto = antes[-1:] in tuple("abcdefgh") and sum(c.isalpha() for c in antes) <= LETRAS_DO_LANCE
    if (curto or _ATE_A_CHEGADA.search(antes)) and not depois[:1].isalpha():
        return False
    minusculas = sum(c.islower() for c in antes + depois)
    if minusculas < 3 or any(c.isdigit() for c in em_volta):
        return minusculas >= 1 and hesitacao >= HESITACAO
    return hesitacao >= HESITACAO_EM_PALAVRA


__all__ = [
    "ALTURA_BAIXA",
    "ALTURA_DO_S",
    "DE_OUTRA",
    "DO_A",
    "DO_A_CERTO",
    "DO_S_MAIUSCULO",
    "HESITACAO",
    "HESITACAO_EM_PALAVRA",
    "LARGURA",
    "LETRAS_DO_LANCE",
    "LIGADO",
    "corrigir",
]
