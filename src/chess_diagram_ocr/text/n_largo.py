"""O `n` largo demais para ser um `n`: `Schwan` por `Schwarz`, `un` por `um`, `Tunier` por `Turnier`.

Reduzidos a 32x32, o `rz`, o `rs`, o `ra`, o `ru` colados e o próprio `m` parecem um `n`, e o dicionário nem sempre
acusa: `Schwan`, `un`, `Dane` e `inner` existem. A largura acusa. Em 106 folhas de 16 livros o `n` fica por volta de uma
altura-de-x, e nenhuma caixa de uma e meia lida `n` era um (2026-12-27). O que ela é, dizem os pedaços, o dicionário e
as hastes, que no `m` são três.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np

from .boxes import Caixa
from .palavras_curtas import conhecida_ou_curta

LIGADO = True
"""`False` devolve a leitura de antes."""

LARGURA = 1.5
"""Em alturas-de-x: daqui para cima não é `n`."""

LARGURA_DUVIDOSA = 1.35
"""Daqui até `LARGURA` só troca a palavra que não existe por uma que existe (`joueun`, `Noin`)."""

LARGURA_MAXIMA = 2.2
"""Acima disto são três letras ou mais."""

CONTRA_A_LINHA = 1.35
"""Vezes a largura dos outros `n` e `u` da linha: a letra larga do livro não é letra colada."""

ALTURA_BAIXA = 1.15
"""Em alturas-de-x: só na caixa baixa se contam as hastes. Na alta entra a letra vizinha (`Le3` lido `In`)."""

CERTEZA = 0.7
"""Dos pedaços, para trocar sem o dicionário."""

CERTEZA_DO_RN = 0.9
"""O `rn` tem as três hastes do `m`, e é mais raro."""

FAIXA_DAS_HASTES = (0.3, 0.6)
"""Em alturas-de-x acima da linha de base: abaixo dos arcos e acima das serifas."""

HASTE_CHEIA = 0.95
"""Fração da faixa que a coluna da haste em pé enche."""

SEM_CORTE = ("rz", "rs", "rr", "ra", "ru")
"""O que a caixa pode ser quando os pedaços não dizem. Só o dicionário escolhe, e só se uma delas serve."""


def corrigir(
    lidos: Sequence[tuple[str, float]],
    caixas: Sequence[Caixa],
    binaria: np.ndarray,
    lexico: frozenset[str],
    ler_pedacos: Callable[[Sequence[Caixa]], list[list[tuple[str, float]]]],
    *,
    xh: float | None,
) -> list[tuple[str, float]]:
    """As letras que estão de fato na caixa lida `n`, numa caixa só, como a ligadura."""
    saida = list(lidos)
    if not LIGADO or not xh or len(lidos) != len(caixas):
        return saida
    largos = [k for k, (char, _) in enumerate(lidos) if char == "n" and LARGURA_DUVIDOSA * xh <= caixas[k].largura <= LARGURA_MAXIMA * xh]
    if not largos:
        return saida
    larguras = {k: c.largura for k, ((char, _), c) in enumerate(zip(lidos, caixas, strict=True)) if char in ("n", "u")}

    from .dicionario import palavras
    from .figurina_em_palavra import leituras_da_caixa

    for inicio, fim in palavras(caixas, lidos):
        for k in (k for k in largos if inicio <= k < fim):
            outras = [largura for i, largura in larguras.items() if i != k]
            # O quarto mais estreito, e não o meio: na mesma linha pode haver mais de um colado.
            if outras and caixas[k].largura < CONTRA_A_LINHA * float(np.percentile(outras, 25)):
                continue
            antes, depois = ("".join(c for c, _ in p) for p in (saida[inicio:k], saida[k + 1 : fim]))
            if antes[-1:].isupper() and len(antes) > 1:  # linha de maiúsculas
                continue
            leituras = [
                (p, t)
                for p, t in leituras_da_caixa(caixas[k], binaria, ler_pedacos, xh=xh, abre_a_palavra=False)
                if t.isalpha() and t.islower() and (len(t) == 2 or t == "m")
            ]
            nova = _escolher(antes, depois, leituras, caixas[k], binaria, lexico, xh)
            if nova is not None:
                saida[k] = (nova[1], nova[0])
    return saida


def _escolher(
    antes: str, depois: str, leituras: Sequence[tuple[float, str]], caixa: Caixa, binaria: np.ndarray, lexico: frozenset[str], xh: float
) -> tuple[float, str] | None:
    """`(certeza, letras)`, ou `None` para deixar o `n`."""

    def existe(letras: str) -> bool:
        # O `ß` ainda está escrito `B`: `eszett` roda depois.
        return conhecida_ou_curta(f"{antes}{letras}{depois}".replace("B", "ß"), lexico)

    if caixa.largura < LARGURA * xh:
        if not lexico or existe("n"):
            return None
        return next(((p, t) for p, t in leituras if existe(t)), None)
    baixa = caixa.altura <= ALTURA_BAIXA * xh
    em_pe, cruzadas = _hastes(binaria, caixa, xh) if baixa else (0, 0)
    sem_corte = 0.5
    # O `rn` só depois do `m`: o `m` partido depois da primeira haste é um `rn`.
    provadas = [(p, t) for p, t in leituras if existe(t)]
    for p, t in provadas:
        if t != "rn":
            return (p, t)
    if em_pe == 3 and existe("m"):
        return (sem_corte, "m")
    if provadas:
        return provadas[0]
    if leituras and leituras[0][0] >= (CERTEZA_DO_RN if leituras[0][1] == "rn" else CERTEZA):
        return leituras[0]
    if em_pe == 3 and not leituras:  # o `rs` grosso também tem três, e se deixa cortar
        return (sem_corte, "m")
    if baixa:
        possiveis = [t for t in SEM_CORTE if existe(t)]
        if len(possiveis) == 1:
            return (sem_corte, possiveis[0])
        if not possiveis and cruzadas == 3 and existe("m"):  # o `m` itálico, de hastes deitadas
            return (sem_corte, "m")
    return None


def _hastes(binaria: np.ndarray, caixa: Caixa, xh: float) -> tuple[int, int]:
    """Quantas hastes em pé a letra tem, e quantos traços uma linha dela corta. A diagonal do `z` só conta na segunda."""
    de, ate = (round(caixa.y2 - v * xh) for v in reversed(FAIXA_DAS_HASTES))
    faixa = binaria[max(0, de) : max(0, ate), caixa.x1 : caixa.x2] > 0
    if faixa.size == 0:
        return (0, 0)
    return (int(_tracos(faixa.mean(axis=0)[None] >= HASTE_CHEIA)[0]), int(np.median(_tracos(faixa))))


def _tracos(linhas: np.ndarray) -> np.ndarray:
    """Quantos trechos de tinta há em cada linha."""
    antes = np.pad(linhas, ((0, 0), (1, 0)))[:, :-1]
    return (linhas & ~antes).sum(axis=1)


__all__ = ["LARGURA", "LARGURA_DUVIDOSA", "LARGURA_MAXIMA", "LIGADO", "SEM_CORTE", "corrigir"]
