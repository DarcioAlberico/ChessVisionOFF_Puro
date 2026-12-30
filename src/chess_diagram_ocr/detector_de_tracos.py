"""Acha as setas, retas e molduras impressas num tabuleiro recortado, pela geometria e sem modelo.

É o par de `detector_de_marcas.py`: aquele lê a marca que pertence a uma casa, este lê o traço que
atravessa casas. A saída é sugestão, e a pessoa confirma na conferência.

**Só procura onde os livros riscam.** Os traços anotados até 2026-12-25 (65, em cinco livros) correm todos
por fila, coluna ou diagonal, pelo centro das casas ou pela grade. São umas sessenta linhas possíveis num
tabuleiro, e olhar só para elas é o que separa um traço do contorno de uma peça ou da hachura. Seta em
outro ângulo, como a do salto de cavalo, não é achada. Também não é a de menos de uma casa, que não se
distingue de um peão, e a de ponta sobre a casa hachurada pode sair como reta: ali a hachura fura a ponta.

**Medido em 2026-12-25.** Nos 27 diagramas com traço, 48 dos 65 traços e 22 das 28 setas, com 2 a mais; os
limites foram ajustados sobre esses mesmos diagramas. Em 800 amostras comuns que não serviram de ajuste, 4
alarmes. Fora as setas curtas, o que mais se perde é a reta diagonal no sentido da hachura, que se confunde
com ela, e a moldura fina que some sobre as casas escuras.

O módulo não importa Qt nem torch.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from . import marcas_de_casa as mc
from .detector_de_marcas import FOLGA_DE_ALINHAMENTO, LADO_DA_CASA, _casa_tipica

__all__ = ["sugerir_tracos"]

C = LADO_DA_CASA
LADO = 8 * C

ALCANCE = 26
"""Até onde se olha para cada lado do eixo, em pixels da casa de 80: a meia largura da ponta e folga."""
DESVIO_DO_EIXO = 8
"""Quanto o eixo impresso pode sair da linha ideal: a grade do recorte nunca é exata."""
FLANCO = (9, 17)
"""A faixa, dos dois lados do eixo, que tem de estar limpa para a tinta ser traço."""
TINTA_MINIMA = 38.0
"""O quanto mais escuro que a casa vazia, de 0 a 255, conta como tinta."""

FOLGA_DO_TRACEJADO = 0.24
"""O vão, em casas, que ainda é o mesmo traço."""
OBSTACULO_MAXIMO = 1.0
"""O quanto de peça, em casas, a reta pode atravessar."""
COMPRIMENTO_MINIMO = 1.0
COMPRIMENTO_NA_GRADE = 1.75
"""Na divisa das casas a sobra de uma borda mal alinhada tem o tamanho de uma casa, e não é traço."""
COMPRIMENTO_DA_SETA = 0.95
"""Mais curta que isso não se distingue do peão e da marca que moram numa casa só."""
PECA_MINIMA = 0.6
"""O obstáculo menor que isso é a ponta da própria seta, e não uma peça no caminho."""
PEDACO_DE_LADO = 0.2
FOLGA_DO_CANTO = 0.8
COBERTURA_DO_LADO = 0.6
"""O quanto do lado da moldura se vê: sobre a casa escura ela some."""
FINO_ENTRE_PECAS = 1.0
"""O quanto de tinta fina, em casas, a linha que cruza peça tem de ter: dois peões na coluna dão menos."""
COMPRIMENTO_NA_HACHURA = 2.1
"""Mais que a diagonal de uma casa: um risco da hachura atravessa a casa dele inteira, e só ela."""
CHEIA = 0.96
"""A fração fina da linha sem falha: é o que se pede dela onde a hachura ou a base das peças a imitam."""
PONTA_ROMBA = 12
ERRO_DA_PONTA = 0.04
"""O quanto a ponta pode fugir do triângulo, em fração da base dela."""
COBERTURA_MINIMA = 0.42
"""A fração fina do trecho, fora dos obstáculos. O pontilhado do *Manual de Finales* fica perto de 0,5."""


@dataclass(frozen=True)
class _Linha:
    """Uma das linhas possíveis: do ponto `de` ao `para`, em casas."""

    de: tuple[float, float]
    para: tuple[float, float]

    @property
    def comprimento(self) -> float:
        return float(np.hypot(self.para[0] - self.de[0], self.para[1] - self.de[1]))

    @property
    def na_grade(self) -> bool:
        """Se corre pela divisa entre casas: é onde moram as molduras."""
        reta = self.de[0] == self.para[0] or self.de[1] == self.para[1]
        fixo = self.de[0] if self.de[0] == self.para[0] else self.de[1]
        return reta and float(fixo).is_integer()

    @property
    def diagonal(self) -> int | None:
        """1 na diagonal `/` das casas escuras, -1 na `\\`. `None` fora delas: ali não há hachura."""
        dx, dy = self.para[0] - self.de[0], self.para[1] - self.de[1]
        if dx == 0 or dy == 0:
            return None
        sobe = dy < 0
        if int(self.de[0] + self.de[1] - sobe) % 2 == 0:
            return None
        return 1 if sobe else -1

    def ponto(self, casas: float) -> tuple[float, float]:
        f = casas / self.comprimento
        return self.de[0] + f * (self.para[0] - self.de[0]), self.de[1] + f * (self.para[1] - self.de[1])


@lru_cache(maxsize=1)
def _linhas() -> tuple[_Linha, ...]:
    linhas = []
    for meio in range(1, 16):
        k = meio / 2
        linhas += [_Linha((0.0, k), (8.0, k)), _Linha((k, 0.0), (k, 8.0))]
    for k in range(-6, 7):
        a, b = max(0, k), max(0, -k)
        n = 8 - abs(k)
        linhas += [
            _Linha((float(a), float(b)), (float(a + n), float(b + n))),
            _Linha((float(a), 8.0 - b), (float(a + n), 8.0 - b - n)),
        ]
    return tuple(linhas)


@lru_cache(maxsize=1)
def _mapas() -> tuple[tuple[np.ndarray, np.ndarray], ...]:
    """Onde amostrar cada linha: uma coluna por pixel de comprimento, uma fila por pixel de afastamento."""
    mapas = []
    lados = np.arange(-ALCANCE, ALCANCE + 1, dtype=np.float32)[:, None]
    for linha in _linhas():
        n = int(linha.comprimento * C)
        t = (np.arange(n, dtype=np.float32) + 0.5)[None, :]
        ux = (linha.para[0] - linha.de[0]) / linha.comprimento
        uy = (linha.para[1] - linha.de[1]) / linha.comprimento
        mapas.append(
            (
                (linha.de[0] * C + t * ux - lados * uy - 0.5).astype(np.float32),
                (linha.de[1] * C + t * uy + lados * ux - 0.5).astype(np.float32),
            )
        )
    return tuple(mapas)


def _sentido_da_hachura(casa_escura: np.ndarray) -> int:
    """1 se a casa escura é riscada em `/`, -1 em `\\`, 0 se é lisa, pontilhada ou quadriculada."""
    miolo = casa_escura[C // 8 : -C // 8, C // 8 : -C // 8].astype(np.float32)
    gx, gy = cv2.Sobel(miolo, cv2.CV_32F, 1, 0), cv2.Sobel(miolo, cv2.CV_32F, 0, 1)
    energia = float((gx * gx + gy * gy).mean())
    if energia < 400.0:
        return 0
    coerencia = float((2 * gx * gy).mean()) / energia
    return 1 if coerencia > 0.3 else -1 if coerencia < -0.3 else 0


def _tinta(tabuleiro_rgb: np.ndarray) -> tuple[np.ndarray, int]:
    """O quanto cada pixel é mais escuro que a casa vazia da cor dele, e o sentido da hachura."""
    cinza = cv2.cvtColor(tabuleiro_rgb, cv2.COLOR_RGB2GRAY)
    cinza = cv2.GaussianBlur(cv2.resize(cinza, (LADO, LADO), interpolation=cv2.INTER_AREA), (3, 3), 0.8)
    celulas = [cinza[f * C : (f + 1) * C, c * C : (c + 1) * C] for f in range(8) for c in range(8)]
    folga = FOLGA_DE_ALINHAMENTO
    saida = np.zeros((LADO, LADO), np.float32)
    # A hachura nunca cai no mesmo lugar em duas casas: o fundo é o mais escuro da vizinhança de um pixel.
    tipicas = [
        cv2.copyMakeBorder(_casa_tipica(celulas, p), folga, folga, folga, folga, cv2.BORDER_REPLICATE) for p in (0, 1)
    ]
    for i, celula in enumerate(celulas):
        f, c = divmod(i, 8)
        tipica = tipicas[(f + c) % 2]
        _, _, (dx, dy), _ = cv2.minMaxLoc(cv2.matchTemplate(tipica, celula, cv2.TM_SQDIFF))
        fundo = tipica[dy : dy + C, dx : dx + C]
        fundo = cv2.erode(fundo, np.ones((3, 3), np.uint8), borderType=cv2.BORDER_REPLICATE)
        saida[f * C : (f + 1) * C, c * C : (c + 1) * C] = fundo.astype(np.float32) - celula
    return saida, _sentido_da_hachura(tipicas[1])


@dataclass(frozen=True)
class _Trecho:
    linha: _Linha
    de: float
    para: float
    cheio: float
    ponta_no_de: bool = False
    ponta_no_para: bool = False


def _fino_e_obstaculo(escuro: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    """Onde a linha tem tinta fina e onde tem peça, no eixo em que ela tem mais tinta fina."""
    a, b = FLANCO
    soma = np.vstack([np.zeros((1, escuro.shape[1]), np.int32), np.cumsum(escuro, axis=0, dtype=np.int32)])

    def faixa(centro: int, de: int, ate: int) -> np.ndarray:
        return soma[centro + ate + 1] - soma[centro + de]

    melhor: tuple[int, np.ndarray, np.ndarray, int] | None = None
    for desvio in range(-DESVIO_DO_EIXO, DESVIO_DO_EIXO + 1):
        centro = ALCANCE + desvio
        eixo = faixa(centro, -1, 1) >= 2
        limpo = (faixa(centro, a, b) <= 2) & (faixa(centro, -b, -a) <= 2)
        fino = eixo & limpo
        quanto = int(fino.sum()) * 100 - abs(desvio)
        if melhor is None or quanto > melhor[0]:
            melhor = quanto, fino, faixa(centro, -b, b) >= 10, centro
    assert melhor is not None
    return melhor[1], melhor[2] & ~melhor[1], melhor[3]


def _juntar(fino: np.ndarray, obstaculo: np.ndarray, pontas: _Pontas) -> list[tuple[int, int]]:
    """Os trechos `[de, para)` de tinta fina, com o tracejado e as peças do caminho por dentro.

    Seta não se junta por baixo de peça: a dama que ataca para os dois lados é o começo de duas.
    """
    bordas = np.flatnonzero(np.diff(np.concatenate([[0], fino.astype(np.int8), [0]])))
    trechos: list[tuple[int, int]] = []
    for de, para in zip(bordas[::2], bordas[1::2], strict=True):
        if para - de < 3:
            continue
        if trechos:
            ultimo = trechos[-1][1]
            peca = int(obstaculo[ultimo:de].sum())
            cabe = pontas.no_fim(ultimo - 1) is None and pontas.no_comeco(int(de)) is None
            cabe = cabe and peca <= OBSTACULO_MAXIMO * C and (de - ultimo - peca) <= FOLGA_DO_TRACEJADO * C
            if cabe and peca > PECA_MINIMA * C:
                cabe = pontas.no_comeco(trechos[-1][0]) is None and pontas.no_fim(_fim(bordas, de)) is None
            if cabe:
                trechos[-1] = (trechos[-1][0], int(para))
                continue
        trechos.append((int(de), int(para)))
    return trechos


def _fim(bordas: np.ndarray, de: int) -> int:
    """O último ponto do trecho que começa em `de`, com o tracejado e a ponta que ele emenda."""
    i = int(np.searchsorted(bordas, de))
    while i + 2 < len(bordas) and bordas[i + 2] - bordas[i + 1] <= PECA_MINIMA * C:
        i += 2
    return int(bordas[i + 1]) - 1


def _larguras(escuro: np.ndarray, centro: int) -> np.ndarray:
    """A largura da tinta contígua ao eixo, em cada ponto da linha. Zero onde o eixo está limpo."""
    n = escuro.shape[1]
    limpo = ~escuro
    acima = np.argmax(np.vstack([limpo[:centro][::-1], np.ones((1, n), bool)]), axis=0)
    abaixo = np.argmax(np.vstack([limpo[centro + 1 :], np.ones((1, n), bool)]), axis=0)
    return np.where(escuro[centro], acima + abaixo + 1, 0)


def _bicos(larguras: np.ndarray) -> list[tuple[int, float]]:
    """Os bicos de seta que apontam para o fim da linha: onde estão e o quanto fogem do triângulo.

    Lidos do bico para dentro: a largura cresce por igual até a base e ali cai de repente para a do traço.
    Peça também alarga, mas não cai para um traço fino do outro lado.
    """
    menor, maior, haste = int(0.14 * C), int(0.55 * C), 9
    fundo = maior + haste
    if len(larguras) < fundo:
        return []
    # Uma fila por bico possível, da ponta para dentro; antes do começo da linha não há tinta.
    dentro = sliding_window_view(np.concatenate([np.zeros(fundo - 1, larguras.dtype), larguras]), fundo)[:, ::-1]
    onde = np.flatnonzero((larguras >= 1) & (larguras <= PONTA_ROMBA) & (dentro.max(axis=1) >= 0.16 * C))
    if not len(onde):
        return []
    w = dentro[onde].astype(np.float32)
    erros = np.full(len(onde), np.inf, np.float32)
    for base in range(menor, maior):
        topo = w[:, base - 2 : base + 1].max(axis=1)
        depois = w[:, base + 3 : base + haste]
        serve = (topo >= 0.16 * C) & (topo <= 0.6 * C) & (depois.max(axis=1) <= 0.45 * topo) & (depois.min(axis=1) >= 1)
        if not serve.any():
            continue
        v, alto = w[serve], topo[serve][:, None]
        ideal = v[:, :1] + (alto - v[:, :1]) * np.arange(base, dtype=np.float32) / base
        erros[serve] = np.minimum(erros[serve], np.abs(v[:, :base] - ideal).mean(axis=1) / alto[:, 0])
    return [(int(t), float(e)) for t, e in zip(onde, erros, strict=True) if e < ERRO_DA_PONTA]


@dataclass(frozen=True)
class _Pontas:
    """As pontas de uma linha nos dois sentidos."""

    adiante: list[tuple[int, float]]
    atras: list[tuple[int, float]]

    @classmethod
    def de_larguras(cls, larguras: np.ndarray) -> _Pontas:
        n = len(larguras)
        return cls(_bicos(larguras), [(n - 1 - t, e) for t, e in _bicos(larguras[::-1])])

    def no_fim(self, fim: int) -> int | None:
        """O bico da seta que segue adiante e termina perto de `fim`, ou `None`."""
        perto = [(e, t) for t, e in self.adiante if -0.12 * C <= t - fim < 0.5 * C]
        return min(perto)[1] if perto else None

    def no_comeco(self, comeco: int) -> int | None:
        perto = [(e, t) for t, e in self.atras if -0.12 * C <= comeco - t < 0.5 * C]
        return min(perto)[1] if perto else None


def _trechos(tinta: np.ndarray, hachura: int = 0) -> list[_Trecho]:
    achados = []
    for linha, (mx, my) in zip(_linhas(), _mapas(), strict=True):
        escuro = cv2.remap(tinta, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE) > TINTA_MINIMA
        fino, obstaculo, centro = _fino_e_obstaculo(escuro)
        # Nenhum livro põe seta na divisa das casas; lá só há reta e lado de moldura.
        pontas = _Pontas([], []) if linha.na_grade else _Pontas.de_larguras(_larguras(escuro, centro))
        for de, para in _juntar(fino, obstaculo, pontas):
            quanto = int(fino[de:para].sum())
            livre = max(1, para - de - int(obstaculo[de:para].sum()))
            antes, depois = pontas.no_comeco(de), pontas.no_fim(para - 1)
            inicio, fim = de if antes is None else antes, para if depois is None else depois
            com_ponta = (antes is not None or depois is not None) and not linha.na_grade
            minimo = PEDACO_DE_LADO if linha.na_grade else COMPRIMENTO_DA_SETA if com_ponta else COMPRIMENTO_MINIMO
            if fim - inicio < minimo * C:
                continue
            confunde = not com_ponta and linha.diagonal == hachura
            if confunde and (quanto < CHEIA * (para - de) or para - de < COMPRIMENTO_NA_HACHURA * C):
                continue
            if not linha.na_grade and para - de - livre > 0.15 * C and quanto < FINO_ENTRE_PECAS * C:
                continue
            if not com_ponta and (quanto / livre < COBERTURA_MINIMA or quanto < COBERTURA_MINIMA * (para - de)):
                continue
            achados.append(_Trecho(linha, inicio / C, fim / C, quanto / (para - de), com_ponta and antes is not None, com_ponta and depois is not None))
    return achados


def _molduras(trechos: list[_Trecho]) -> tuple[list[mc.Traco], set[int]]:
    """As molduras que os trechos da grade formam, e os trechos que elas usaram."""
    lados: dict[tuple[str, int], list[tuple[int, float, float]]] = {}
    for i, t in enumerate(trechos):
        if t.linha.na_grade:
            deitado = t.linha.de[1] == t.linha.para[1]
            lados.setdefault(("h" if deitado else "v", int(t.linha.de[1 if deitado else 0])), []).append((i, t.de, t.para))

    def lado(eixo: str, onde: int, a: int, b: int) -> set[int] | None:
        """Os trechos que cobrem o lado, sem que a linha siga além dos cantos."""
        coberto, passa, quais = 0.0, 0.0, set()
        comeca, acaba = float(b), float(a)
        for i, de, para in lados.get((eixo, onde), []):
            dentro = min(para, b) - max(de, a)
            if dentro > 0:
                coberto += dentro
                quais.add(i)
                comeca, acaba = min(comeca, de), max(acaba, para)
                passa = max(passa, a - de, para - b)
        if coberto >= COBERTURA_DO_LADO * (b - a) and max(passa, comeca - a, b - acaba) <= FOLGA_DO_CANTO:
            return quais
        return set() if onde in (0, 8) else None

    molduras: list[mc.Traco] = []
    usados: set[int] = set()
    for x0 in range(8):
        for x1 in range(x0 + 1, 9):
            for y0 in range(8):
                for y1 in range(y0 + 1, 9):
                    partes = [lado("h", y0, x0, x1), lado("h", y1, x0, x1), lado("v", x0, y0, y1), lado("v", x1, y0, y1)]
                    if any(p is None for p in partes):
                        continue
                    vistos = [p for p in partes if p]
                    if len(vistos) < 2 or (max if len(vistos) > 2 else min)(x1 - x0, y1 - y0) < 2:
                        continue
                    molduras.append(mc.Traco(mc.MOLDURA, (float(x0), float(y0)), (float(x1), float(y1))))
                    usados.update(*vistos)
    return molduras, usados


def sugerir_tracos(tabuleiro_rgb: np.ndarray) -> tuple[mc.Traco, ...]:
    """As setas, retas e molduras que este recorte parece ter. É sugestão: a pessoa confirma."""
    trechos = _trechos(*_tinta(tabuleiro_rgb))
    tracos, usados = _molduras(trechos)
    for i, t in enumerate(trechos):
        if i in usados or (t.linha.na_grade and (t.para - t.de < COMPRIMENTO_NA_GRADE or t.cheio < CHEIA)):
            continue
        de, para = mc.na_grade(*t.linha.ponto(t.de)), mc.na_grade(*t.linha.ponto(min(t.para, t.linha.comprimento)))
        if de == para:
            continue
        if t.ponta_no_de and not t.ponta_no_para:
            de, para = para, de
        tracos.append(mc.Traco(mc.SETA if t.ponta_no_de or t.ponta_no_para else mc.RETA, de, para))
    return tuple(tracos)
