"""O `ß` do alemão, que o modelo de glifo não tem entre as classes.

`daB`, `WeiB`, `läBt`, `weif3en`, `wei0e`: sem a classe, o `ß` sai como a letra mais parecida, quase sempre `B`. Mais
treino não o conserta enquanto a classe não existir; a posição na palavra e o dicionário, sim.

**O dicionário já o conhece**: ele confere em `casefold`, em que `ß` é `ss`, e `daß` e `dass` são a mesma entrada.

Duas portas. **`B` depois de vogal minúscula**, no meio ou no fim da palavra: nenhuma língua do acervo escreve isso, e a
troca vale mesmo se a palavra não está na lista (`gröBere`), salvo quando os dois lados são palavra: é o espaço que
faltou de `theBlack`, de `theBe3` e de `diagramaB`. **O dígito e o `f3`** só trocam se a palavra passa a existir, onde
não cabe um lance: `Wei0` e `wei3en`, e não `Sc3` (`Scß`), `Ta8` nem `da3`, que pode ser `daß` e pode ser o peão. Letra comum não entra: com ela,
`gab` virava `gaß`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from .boxes import Caixa
from .lexico import conhecida, de_outra_lingua
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""`False` devolve a leitura de antes."""

ALTURA = (1.2, 1.8)
"""A caixa do `ß`, em alturas-de-x: a haste dele tem a altura do `h`."""

LARGURA = (0.6, 1.4)
"""Uma letra só."""

OUTRAS = frozenset({"f3", "0", "3", "6", "8"})
"""O que mais o modelo escreve no lugar dele, e que não é letra."""

_VOGAIS = frozenset("aeiouäöüáàâãéêíóôõú")
_COLUNAS = frozenset("abcdefgh")
_CASA_DO_BISPO = re.compile(r"[a-h]?[1-8]?[x:]?[a-h][1-8]")


def _e_do_b(antes: str, depois: str, lexico: frozenset[str]) -> bool:
    """`B` depois de vogal minúscula, sem ser a maiúscula de uma palavra colada à de antes?"""
    if antes[-1:] not in _VOGAIS or depois[:1].isdigit() or depois[:1].isupper():
        return False
    if _existe(antes, lexico) and conhecida("B" + depois, lexico):
        return False
    if depois[:1].isalpha() and not _CASA_DO_BISPO.match(depois):
        return True
    # `theBe3`, `diagramaB`: o bispo ou a letra solta, colados à palavra de antes. O léxico não serve aqui, porque os
    # nomes dele perderam o `ß` (`vorsto`): vale a palavra de outra língua que com `ß` não seja nenhuma (`daBe4`).
    return conhecida(f"{antes}ß", lexico) or not (len(antes) > 1 and de_outra_lingua(antes))


def _cabe_um_lance(antes: str, char: str) -> bool:
    """`Sc3`, `da3`, `Laf3`: a coluna antes do dígito, ou poucas letras antes da casa?"""
    if char == "f3":
        return len(antes) < 3 and not antes.islower()
    return antes[-1] in _COLUNAS and char != "0"


def _existe(palavra: str, lexico: frozenset[str]) -> bool:
    return conhecida(palavra, lexico) or conhecida_ou_curta(palavra, lexico)


def corrigir(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    lexico: frozenset[str],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """Escreve o `ß` onde a palavra o pede."""
    saida = list(lidos)
    if not LIGADO or not lexico or not lidos or not xh or len(lidos) != len(caixas):
        return saida

    from .dicionario import palavras

    for inicio, fim in palavras(caixas, lidos):
        for k in range(inicio + 1, fim):
            char, confianca = saida[k]
            if char != "B" and char not in OUTRAS:
                continue
            caixa = caixas[k]
            if not (ALTURA[0] * xh <= caixa.altura <= ALTURA[1] * xh and LARGURA[0] * xh <= caixa.largura <= LARGURA[1] * xh):
                continue
            antes = "".join(c for c, _ in saida[inicio:k])
            depois = "".join(c for c, _ in saida[k + 1 : fim])
            if not antes[-1:].islower():
                continue
            existe = conhecida(f"{antes}ß{depois}", lexico)
            if char == "B":
                troca = existe or _e_do_b(antes, depois, lexico)
            else:
                troca = existe and not _cabe_um_lance(antes, char) and not _existe(antes + char + depois, lexico)
            if troca:
                saida[k] = ("ß", confianca)
    return saida


__all__ = ["ALTURA", "LARGURA", "LIGADO", "OUTRAS", "corrigir"]
