"""A casa que tem a altura da minúscula: `dif8er` por `dieser`, `vef8uchen` por `versuchen`, `Schwaf2` por `Schwarz`.

O modelo tem classes de duas letras, e entre elas estão as casas (`f8`, `f2`, `h3`). Em impressão antiga duas letras
encostadas, reduzidas a 32x32, caem nelas: o `s` vira `8` ou `3`, e o `z`, `2`. A altura acusa: a casa tem a do
algarismo, e o par, a do `x`.

`colados.algarismo_largo` já troca as que têm um vale onde cortar. Aqui estão as que não têm: a caixa se corta em cada
ponto do miolo, e vale o par que melhor se lê nas duas metades. Em 118 caixas conferidas à vista (2026-12-27, 56
folhas, quase todas do Brinckmann), o par certo é o primeiro em 90, sem o dicionário e sem a lista de pares.

O que tem forma de lance não se examina, salvo `df8`, `af8` e `uf8`, que nesses livros são `des`, `aus` e
`uns`: ali o modelo tem de hesitar, e o dicionário, conhecer a palavra (o `u` e o `i` não são coluna, e basta a leitura).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence

import numpy as np

from .boxes import Caixa
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""`False` devolve a leitura de antes."""

ALTURA = (0.85, 1.22)
"""Em alturas-de-x. A casa impressa começa em 1,24, na linha que tem minúsculas."""

LARGURA = (0.9, 2.5)
"""Em alturas-de-x."""

FORA_DA_LINHA = 0.15
"""Em alturas-de-x, entre o pé da caixa e a linha de base. As duas letras assentam nela."""

MIOLO = (0.30, 0.70)
"""Fração da largura em que o corte pode cair."""

PASSO = 0.04
"""Entre um corte e o seguinte, em fração da largura."""

PARES = ("es", "rs", "us", "ns", "ss", "as", "os", "cs", "re", "rz", "nz", "tz", "ra", "na", "ei", "se", "er", "rr")
"""O que a caixa pode ser."""

PARA_O_DICIONARIO = 0.01
"""Certeza que o par precisa ter para o dicionário o considerar."""

CERTEZA = 0.35
"""Certeza da pior metade que dispensa o dicionário."""

CERTEZA_EM_PALAVRA = 0.1
"""O mesmo, com `LETRAS_DA_PALAVRA` minúsculas em volta: `f8` ali é erro de qualquer jeito."""

LETRAS_DA_PALAVRA = 3

HESITACAO = 0.5
"""O `df8` que é `des` tem menos que isto. A casa de verdade, na mesma impressão, 0,52 ou mais."""

FORA_DO_TABULEIRO = ("i", "u")
"""As letras de `_PALAVRA_COM_FORMA_DE_LANCE` que não são coluna."""

_CASA = re.compile(r"[a-h][1-8]")
# A peça em qualquer caixa: o `S` do cavalo sai `s` (`sf6`), que o dicionário faria `ses`.
FORMA_DE_LANCE = re.compile(r"\W*(\d+\.*)?[A-Za-z♔♕♖♗♘♙]?[a-h]?[1-8]?[-—–x×X:]?[a-h][1-8](\W.*)?")
_PALAVRA_COM_FORMA_DE_LANCE = re.compile(r"\W*[a-hiu](f8|h3)\W*")


def corrigir(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    lexico: frozenset[str],
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """As duas letras no lugar da casa baixa, numa caixa só, como a ligadura."""
    saida = list(lidos)
    if not LIGADO or not xh or len(lidos) != len(caixas) or not any(_CASA.fullmatch(char) for char, _ in lidos):
        return saida

    from .dicionario import palavras

    base = float(np.median([c.y2 for c in caixas]))
    for inicio, fim in palavras(caixas, lidos):
        for k in range(inicio, fim):
            char, certeza = saida[k]
            if not _CASA.fullmatch(char) or not _assenta_baixa(caixas[k], base, xh):
                continue
            antes, depois = ("".join(c for c, _ in p) for p in (saida[inicio:k], saida[k + 1 : fim]))
            inteira = f"{antes}{char}{depois}"
            curta = _PALAVRA_COM_FORMA_DE_LANCE.fullmatch(inteira) is not None
            if (curta and certeza >= HESITACAO) or (not curta and FORMA_DE_LANCE.fullmatch(inteira)):
                continue
            if sum(c.isalpha() for c in antes + depois) == 0:
                continue
            pares, apoio = _pares_da_caixa(caixas[k], binaria, ler_pedacos)
            nova = _escolher(antes, depois, pares, apoio, lexico, so_palavra=curta)
            if nova is not None:
                saida[k] = (nova[1], nova[0])
    return saida


def _assenta_baixa(caixa: Caixa, base: float, xh: float) -> bool:
    return (
        ALTURA[0] * xh <= caixa.altura <= ALTURA[1] * xh
        and LARGURA[0] * xh <= caixa.largura <= LARGURA[1] * xh
        and abs(caixa.y2 - base) <= FORA_DA_LINHA * xh
    )


def _pares_da_caixa(
    caixa: Caixa, binaria: np.ndarray, ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]]
) -> tuple[list[tuple[float, str]], dict[str, float]]:
    """`(certeza da pior metade, par)` dos `PARES`, do melhor para o pior, no melhor corte de cada um; e o apoio de cada
    par, que é a certeza de cada letra no lado dela, somada, ainda que em cortes diferentes."""
    from .figurina_em_palavra import _justa

    pontos = sorted({caixa.x1 + round(caixa.largura * float(v)) for v in np.arange(MIOLO[0], MIOLO[1] + PASSO / 2, PASSO)})
    pontos = [x for x in pontos if caixa.x1 < x < caixa.x2]
    metades = [
        _justa(binaria, Caixa(x1, caixa.y1, x2, caixa.y2)) for x in pontos for x1, x2 in ((caixa.x1, x), (x, caixa.x2))
    ]
    lidas = ler_pedacos(metades) if metades else []
    if len(lidas) != len(metades):
        return ([], {})
    achados: dict[str, float] = {}
    lados: tuple[dict[str, float], dict[str, float]] = ({}, {})
    for lado, leituras in zip(lados, (lidas[::2], lidas[1::2]), strict=True):
        for char, p in (leitura for lida in leituras for leitura in lida):
            lado[char] = max(lado.get(char, 0.0), p)
    for esquerda, direita in zip(lidas[::2], lidas[1::2], strict=True):
        for a, p_a in esquerda:
            for b, p_b in direita:
                if a + b in PARES:
                    achados[a + b] = max(achados.get(a + b, 0.0), min(p_a, p_b))
    apoio = {par: lados[0].get(par[0], 0.0) + lados[1].get(par[1], 0.0) for par in PARES}
    return (sorted(((p, par) for par, p in achados.items()), reverse=True), apoio)


def _escolher(
    antes: str,
    depois: str,
    pares: Sequence[tuple[float, str]],
    apoio: Mapping[str, float],
    lexico: frozenset[str],
    *,
    so_palavra: bool,
) -> tuple[float, str] | None:
    """`(certeza, par)`, ou `None` para deixar a casa."""

    def existe(par: str) -> bool:
        # O `l` ainda sai `1`, e o `ß`, `B`: quem os corrige roda depois.
        return conhecida_ou_curta(f"{antes}{par}{depois}".replace("1", "l").replace("B", "ß"), lexico)

    if lexico:
        for p, par in pares:
            if p >= PARA_O_DICIONARIO and existe(par):
                return (max(p, 0.5), par)
        leu_bem = bool(pares) and pares[0][0] >= CERTEZA
        possiveis = [] if so_palavra or leu_bem else [par for par in PARES if existe(par)]
        if possiveis:  # `dieser` e o sobrenome `Dinser`: a letra que se viu decide
            return (0.5, max(possiveis, key=lambda par: apoio.get(par, 0.0)))
    if not pares or (so_palavra and antes[-1:] not in FORA_DO_TABULEIRO):
        return None
    em_palavra = sum(c.islower() for c in antes + depois) >= LETRAS_DA_PALAVRA
    return pares[0] if pares[0][0] >= (CERTEZA_EM_PALAVRA if em_palavra else CERTEZA) else None


__all__ = ["ALTURA", "CERTEZA", "CERTEZA_EM_PALAVRA", "FORMA_DE_LANCE", "HESITACAO", "LARGURA", "LIGADO", "MIOLO", "PARES", "corrigir"]
