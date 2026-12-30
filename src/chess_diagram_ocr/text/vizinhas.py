"""O recorte da linha sem o que não é dela: a letra da margem e o pedaço das linhas vizinhas (S-773).

**O Tesseract respondia nada, ou lixo, a uma linha bem impressa.** Medido na prata em 2026-12-26: na folha 226 de um livro
alemão ele perdia 9,6% da prosa que a folha inteira, lida por ele mesmo, perdia em 1,6%. O recorte explicava as duas coisas:

- o nome do jogador está impresso **de lado, na margem**, e cada letra dele entra na linha que passa ao lado. Ela tem o dobro
  da altura do texto, a caixa da linha estica até ela, e o recorte sai com metade da linha de cima e metade da de baixo;
- num scan torto, ou com a sombra da lombada, a caixa é a certa e mesmo assim corta o pé ou a cabeça das vizinhas.

`sem_letra_de_margem` resolve o primeiro, na linha; `limpar` resolve o segundo, no recorte. O `psm 7` espera uma linha só.

**A letra da margem só sai quando se repete na mesma coluna**, em `LINHAS_COM_MARGEM` linhas ou mais. O número grande de um
capítulo e a capitular também são altos e podem estar longe do texto, e são texto: aparecem uma vez.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from .boxes import Caixa
from .linhas import envolve

LIMPAR_VIZINHAS = True
"""A reversão da S-773: desligada, a linha e o recorte são os de antes."""

VAO_DA_MARGEM = 1.5
"""Vão entre o texto e a letra da margem, em alturas medianas da linha. O espaço entre palavras não chega a uma."""

EXCESSO_DA_MARGEM = 0.35
"""Quanto a letra da margem passa do topo ou do fundo da linha, em alturas medianas. Abaixo disto ela não estica a caixa."""

CAIXAS_DA_MARGEM = 3
"""Quantas caixas, no máximo, a ponta tem: uma letra deitada, ou os riscos de uma sombra."""

MIN_CAIXAS_NA_LINHA = 5
"""Com menos do que isto não há linha de que a ponta destoe."""

LINHAS_COM_MARGEM = 3
"""Em quantas linhas da tira a ponta tem de cair na mesma coluna para ser margem, e não capitular."""


def _ponta(linha: Sequence[Caixa], *, esquerda: bool) -> int:
    """Quantas caixas da ponta são altas demais e estão longe do texto; 0 é nenhuma. `linha` vem ordenada por `x1`."""
    if len(linha) < MIN_CAIXAS_NA_LINHA:
        return 0
    altura = float(np.median([c.altura for c in linha])) or 1.0
    for quantas in range(1, min(CAIXAS_DA_MARGEM, len(linha) - MIN_CAIXAS_NA_LINHA + 1) + 1):
        fora, texto = (linha[:quantas], linha[quantas:]) if esquerda else (linha[-quantas:], linha[:-quantas])
        x0, y0, x1, y1 = envolve(texto)
        _fx0, fy0, _fx1, fy1 = envolve(fora)
        vao = x0 - max(c.x2 for c in fora) if esquerda else min(c.x1 for c in fora) - x1
        excesso = EXCESSO_DA_MARGEM * altura
        if vao > VAO_DA_MARGEM * altura and (fy1 > y1 + excesso or fy0 < y0 - excesso):
            return quantas
    return 0


def _sem_ponta(linhas: Sequence[list[Caixa]], *, esquerda: bool) -> list[list[Caixa]]:
    pontas = [_ponta(linha, esquerda=esquerda) for linha in linhas]
    faixas = [
        envolve(linha[:q] if esquerda else linha[-q:]) if q else None for linha, q in zip(linhas, pontas, strict=True)
    ]
    saida: list[list[Caixa]] = []
    for linha, quantas, faixa in zip(linhas, pontas, faixas, strict=True):
        if faixa is None or sum(f is not None and f[0] < faixa[2] and faixa[0] < f[2] for f in faixas) < LINHAS_COM_MARGEM:
            saida.append(linha)
        else:
            saida.append(linha[quantas:] if esquerda else linha[:-quantas])
    return saida


def sem_letra_de_margem(linhas: Sequence[Sequence[Caixa]]) -> list[list[Caixa]]:
    """As linhas de uma tira sem a letra deitada, ou a sombra, que se repete na margem delas. A ordem das caixas fica."""
    grupos = [list(linha) for linha in linhas]
    if not LIMPAR_VIZINHAS or len(grupos) < LINHAS_COM_MARGEM:
        return grupos
    ordenadas = [sorted(g, key=lambda c: c.x1) for g in grupos]
    ficam = _sem_ponta(_sem_ponta(ordenadas, esquerda=True), esquerda=False)
    saida: list[list[Caixa]] = []
    for grupo, fica in zip(grupos, ficam, strict=True):
        dentro = {id(c) for c in fica}
        saida.append(grupo if len(fica) == len(grupo) else [c for c in grupo if id(c) in dentro])
    return saida


def limpar(recorte: np.ndarray, letras: Sequence[Caixa], *, origem: tuple[int, int]) -> np.ndarray:
    """O recorte com a tinta das linhas vizinhas pintada da cor do papel. **O mesmo objeto se não há nenhuma.**

    `letras` são as caixas da linha em pixels da folha, e `origem` é o canto do recorte nela. Vizinha é a tinta que encosta
    na borda de cima ou na de baixo, não tem o centro em letra nenhuma da linha, **e tem o centro fora da faixa do texto**, do
    topo mediano ao fundo mediano das letras. As duas últimas não são a mesma: o glifo perde letra, e sem a faixa o `p` e o `g`
    de `provoking`, que ele não viu, saíam apagados. O leitor de linha existe para ver o que o glifo não vê.
    """
    if not LIMPAR_VIZINHAS or not letras or recorte.size == 0:
        return recorte
    import cv2

    cinza = cv2.cvtColor(recorte, cv2.COLOR_RGB2GRAY) if recorte.ndim == 3 else recorte
    _, binaria = cv2.threshold(cinza, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    n, rotulos, medidas, _centros = cv2.connectedComponentsWithStats(binaria, connectivity=8)
    x0, y0 = origem
    caixas = np.array([(c.x1 - x0, c.y1 - y0, c.x2 - x0, c.y2 - y0) for c in letras])
    topo, fundo = np.median(caixas[:, 1]), np.median(caixas[:, 3])
    fora = np.zeros(n, dtype=bool)
    for i in range(1, n):
        x, y, largura, altura = (int(v) for v in medidas[i][:4])
        if y > 0 and y + altura < cinza.shape[0]:
            continue
        cx, cy = x + largura / 2, y + altura / 2
        if topo <= cy <= fundo:
            continue
        na_linha = (caixas[:, 0] - 1 <= cx) & (cx <= caixas[:, 2] + 1) & (caixas[:, 1] - 1 <= cy) & (cy <= caixas[:, 3] + 1)
        fora[i] = not na_linha.any()
    if not fora.any():
        return recorte
    # Um pixel de folga leva a franja cinza da letra que sai, e nunca a tinta da que fica.
    tirar = cv2.dilate(fora[rotulos].astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    tirar &= (rotulos == 0) | fora[rotulos]
    limpo = recorte.copy()
    limpo[tirar] = np.percentile(recorte.reshape(-1, *recorte.shape[2:]), 75, axis=0).astype(recorte.dtype)
    return limpo


__all__ = [
    "CAIXAS_DA_MARGEM",
    "EXCESSO_DA_MARGEM",
    "LIMPAR_VIZINHAS",
    "LINHAS_COM_MARGEM",
    "MIN_CAIXAS_NA_LINHA",
    "VAO_DA_MARGEM",
    "limpar",
    "sem_letra_de_margem",
]
