"""As coordenadas impressas **nos pixels** do diagrama: a pendência da S-13 no Hansen.

A S-13 deixou um caso nomeado no ROADMAP: o diagrama impresso **do ponto de vista das pretas**.
As peças estão de pé e a fila 1 fica em cima, então girar a imagem não serve -- poria as peças
de cabeça para baixo --, e o que tem de girar é o mapeamento casa→índice. O passo C10 do ciclo 2
montou tudo isso (`CoordinateRule`, `OrientedPrediction.black_point_of_view`, o `turn` da
política), mas só a **camada de texto** produzia `BoardCoordinates`: num livro em que as
coordenadas são pixels da imagem do diagrama, a regra calava sempre e o caso continuava aberto.

**O relato, medido em 2026-12-07 nos 13 PDFs do Hansen** (`PDF Digitais/`). A detecção acerta
-- caixas 1:1 com as imagens embutidas, e nos `Catastrophes 1-9` as 1.394 batem com o EPUB --,
e o que erra é isto: pelo lado dos reis, 620 dos 1.346 diagramas do `Workbook`, 312 dos 816 do
`Chess Tactics 2` e 170 dos 816 do `Chess Tactics 4` estão impressos do lado das pretas, com a
régua ``1..8`` de cima para baixo e ``H..A`` embaixo. No `Workbook`, dos 116 que estão no EPUB,
os 63 do lado das pretas só batem com o gabarito com a FEN girada, e os 53 do lado das brancas
batem lidos direto: os pixels estavam certos, o mapeamento não.

**Como se lê.** O tabuleiro é achado dentro da caixa pelo ajuste de grade (`fit_inner_board`,
com o mesmo teste de ganho de contraste do `tighten_board`), e as quatro faixas de fora dele
são cortadas em oito fatias -- uma por fila nas laterais, uma por coluna em cima e embaixo. Cada
fatia dá no máximo um glifo, em tinta escura sobre claro (a moldura escura do estilo ChessBase,
com rótulo claro, é invertida), e o classificador de glifos da prosa o pontua **restrito às oito
classes possíveis**. A decisão não é pelo argmax de cada glifo, que nos rótulos de 7 px do
`Workbook` sai ``17154121``: é a log-verossimilhança das duas hipóteses inteiras -- "8 no topo,
a à esquerda" contra "1 no topo, h à esquerda" --, somada sobre todos os rótulos. Rótulo ruim
pesa pouco nas duas, rótulo bom pesa muito numa só.

**Medido**, limiar de 15 (ver `LIMIAR_DE_DECISAO`), nos 4.793 diagramas dos 13 livros do Hansen:
3.926 decididos (2.942 brancas, 984 pretas) e 867 calados.

| conferido contra | certo | errado | cala |
|---|---|---|---|
| gabarito do EPUB (Catastrophes 1-9 e Workbook) | 1.393 | **0** | 118 |
| lado dos reis na leitura das peças | 3.888 | 2 | -- |

As duas discordâncias com os reis, no `Chess Tactics 4` (p163 e p243), são acertos da regra: as
duas imagens têm ``1`` no topo e ``H..A`` embaixo, e quem errou foi a leitura das peças. No `Chess
Tactics 4` a regra cala em 686 dos 816, porque os rótulos borrados não se leem -- e calar é o
certo: aí a cascata segue como era.

**Fora do Hansen**, nas 1.555 caixas do censo arquivado (`docs/metrics/deteccao_20260820_s175.csv`,
38 livros do `PDF/`): **nenhuma** sai do lado das pretas, 343 saem das brancas (Aagaard, Polgar,
Yusupov, Flores Rios...) e o resto cala -- o mesmo que a S-45 achou na camada de texto, 49 de 49
do lado das brancas.

**Quando cala**: sem o modelo de glifos (ele não vem no repositório), com menos de
`MINIMO_DE_ROTULOS` glifos numa faixa, com faixas que discordam entre si, ou com a soma abaixo do
limiar. Em todos esses casos a resposta é `None`, e `CoordinateRule` cala como calava antes.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import cv2
import numpy as np

from .board_detection import INNER_GRID_MIN_CHECKER_GAIN, board_checker_score, fit_inner_board
from .config import DEFAULT_GLYPH_MODEL_PATH
from .orientation import BoardCoordinates
from .settings import load_settings

# **No topo, e não tardio**: o classificador de glifos decide números do relatório de campo desde que
# a régua da imagem existe, e o fecho da S-218 poda o `text/` importado tarde (`OPTIONAL_BACKENDS`).
# Aqui ele entra no digest -- só `text/modelo` e o que ele importa, não o leitor de página.
from .text.modelo import CAMINHO_PADRAO_META, carregar_classificador, impressao_do_arquivo

if TYPE_CHECKING:
    import fitz

logger = logging.getLogger(__name__)

FILAS = "12345678"
COLUNAS = "abcdefgh"

LADO_ALVO_PX = 800
"""Lado, em pixels, com que a caixa do diagrama é renderizada para a leitura dos rótulos.

O mesmo `BOARD_SIZE` do recorte. Os rótulos do `Workbook` têm ~7 px na imagem nativa de 308;
ampliar não cria detalhe, mas põe a fatia numa escala em que os limiares abaixo, que são frações
da casa, não caem abaixo de um pixel."""

ANEL = 0.15
"""Folga em volta da caixa, em fração do lado, para alcançar o rótulo de fora dela.

Na imagem embutida a régua está **dentro** da caixa (é parte da imagem); no achado de contorno a
caixa é o tabuleiro e a régua fica do lado de fora -- uma casa e pouco, 1/8 = 0,125 do lado."""

LARGURA_DA_FAIXA = 0.75
"""Até onde a faixa de rótulos vai, para fora do tabuleiro, em casas."""

FOLGA_DA_FAIXA = 0.04
"""O que se pula junto à borda do tabuleiro, em casas: o filete da grade não é rótulo."""

ESCURO = 110
"""Abaixo disto a coluna (ou linha) de pixels é moldura escura, no estilo ChessBase."""

CONTRASTE_MINIMO = 40
"""Diferença mínima entre fundo e tinta, em níveis de cinza, para a fatia ter um glifo."""

MINIMO_DE_ROTULOS = 4
"""Glifos de uma faixa para ela votar. O mesmo piso de `board_coordinates_for`: a numeração de
um exercício ao lado do diagrama é um glifo só, e não uma régua."""

QUADRATURA_DA_CAIXA = 0.08
"""Diferença máxima entre largura e altura, relativa ao lado maior, para a caixa **ser** o tabuleiro.

Quando o aperto do `fit_inner_board` não vale, a caixa inteira faz as vezes do tabuleiro -- e isso só
é verdade se ela for quadrada. A caixa da p. 100 do `Schiller` (campo, S-99) traz o título da partida
acima do tabuleiro: 109 x 133 pt. Um quadrado encostado no topo pôs a "faixa de baixo" sobre a
primeira fila, e as peças dela votaram como colunas ``h..a`` (-15,5 nats, logo acima do limiar), o
que virou para as pretas um diagrama certo. Sem saber onde o tabuleiro está, a leitura cala. No
Hansen são 6 de 4.793 caixas acima disto; no censo do acervo, 34 de 1.555."""

LIMIAR_DE_DECISAO = 15.0
"""Log-verossimilhança (nats), brancas menos pretas, abaixo da qual a leitura cala.

Medido no Hansen inteiro (ver o docstring do módulo): com 10, 15 ou 25 o número de erros é zero
nos três; o que muda é quanto do `Chess Tactics 4` a regra alcança (255, 130 e 12 diagramas). Uma
régua de oito rótulos legíveis dá de 35 a 110 por faixa, então 15 é menos de meia faixa boa, e o
`Chess Tactics 4`, de rótulo borrado, mostra a distribuição de baixo: 686 abaixo de 15."""


class LeitorDeGlifos(Protocol):
    """O que este módulo usa do classificador de glifos: o alfabeto e as probabilidades."""

    @property
    def classes(self) -> tuple[str, ...]: ...

    def probabilidades(self, recortes: list[np.ndarray]) -> np.ndarray: ...


def _pesos_configurados() -> Path | None:
    """`ocr.glyph_model` (ou `CVOFF_OCR_GLYPH_MODEL`); `None` deixa o `.pt` ao lado do metadado.

    A mesma leitura de `text.recognizer.classificador_configurado`, repetida aqui para o carregador
    sair de `text/modelo` -- que está no fecho medido -- e não do leitor de página, que não está.
    """
    pesos = load_settings().ocr.glyph_model.strip()
    return Path(pesos) if pesos else None


def impressao_do_leitor() -> dict[str, str] | None:
    """Os pesos de glifo que a leitura da régua usaria, para o relatório de campo; `None` sem eles.

    O hash dos pesos já é conferido contra o `char_meta.json` versionado, então o que o relatório
    precisa dizer é **se** o leitor estava lá: sem o `.pt` a régua cala, e o mesmo código mede outro
    número. É a diferença entre o checkout principal e um worktree recém-criado.
    """
    caminho = _pesos_configurados() or DEFAULT_GLYPH_MODEL_PATH
    if not caminho.is_file():
        return None
    return {"file": caminho.name, "sha256": impressao_do_arquivo(caminho)[:16]}


@lru_cache(maxsize=1)
def _leitor_padrao() -> LeitorDeGlifos | None:
    """O classificador de glifos que a configuração aponta, ou `None` quando ele não está lá.

    O mesmo da prosa (`ocr.glyph_model`, ou `CVOFF_OCR_GLYPH_MODEL`): o `.pt` não vem no
    repositório, e sem ele a leitura das coordenadas cala e a orientação segue pela cascata de
    antes. Uma vez só por processo, inclusive a recusa.
    """
    try:
        return carregar_classificador(CAMINHO_PADRAO_META, _pesos_configurados())
    # `ModeloInvalido` (pesos ausentes, de outro treino ou com hash errado) é `RuntimeError`, e o
    # hash é conferido antes do `torch.load`; `ImportError` é o ambiente sem `torch`.
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        logger.info("Coordenadas da imagem desligadas: classificador de glifos indisponível (%s).", exc)
        return None


@dataclass(frozen=True)
class LeituraDasCoordenadas:
    """O que as faixas de rótulos disseram, antes de virar `BoardCoordinates`."""

    por_faixa: dict[str, float] = field(default_factory=dict)
    """Log-verossimilhança, brancas menos pretas, de cada faixa que votou (`esq`, `dir`,
    `baixo`, `cima`)."""

    rotulos: int = 0
    """Quantos glifos votaram, somadas as faixas."""

    @property
    def pontuacao(self) -> float:
        return float(sum(self.por_faixa.values()))

    @property
    def ponto_de_vista_das_brancas(self) -> bool | None:
        """`True`/`False` quando a leitura decide, `None` quando cala."""
        sinais = list(self.por_faixa.values())
        if not sinais:
            return None
        if any(s > 0 for s in sinais) and any(s < 0 for s in sinais):
            return None  # uma faixa diz brancas e outra pretas: leitura errada, ou diagrama espelhado
        if abs(self.pontuacao) < LIMIAR_DE_DECISAO:
            return None
        return self.pontuacao > 0


def quadrado_do_tabuleiro(
    imagem_rgb: np.ndarray, caixa: tuple[float, float, float, float]
) -> tuple[int, int, int] | None:
    """`(x, y, lado)` do tabuleiro de verdade dentro de `caixa`, em pixels de `imagem_rgb`.

    `fit_inner_board` acha a grade dentro da moldura e da régua (na imagem embutida as duas são
    parte da caixa), e o aperto só vale se o contraste de casa subir -- a mesma régua do
    `tighten_board`, sem a qual o tabuleiro hachurado do `Catastrophes 1` encolhia uma fila.
    Sem aperto, a caixa é o tabuleiro: é o caso do achado de contorno -- se ela for quadrada. Não
    sendo (`QUADRATURA_DA_CAIXA`), `None`: o tabuleiro está em algum lugar dentro dela, e chutar um
    canto lê peça como rótulo.

    Não roda o detector de contorno de novo, e é de propósito: medido no Hansen, ele acha o mesmo
    quadrado a poucos pixels deste, por 1 a 3 s contra 40 a 130 ms.
    """
    x0, y0, x1, y1 = (int(round(v)) for v in caixa)
    recorte = imagem_rgb[y0:y1, x0:x1]
    if recorte.size == 0:
        return None
    largura, altura = x1 - x0, y1 - y0
    dentro = fit_inner_board(recorte)
    if dentro is not None:
        ix0, iy0, ix1, iy1 = dentro
        interior = recorte[iy0:iy1, ix0:ix1]
        if interior.size:
            antes = board_checker_score(cv2.resize(recorte, (320, 320)))
            depois = board_checker_score(cv2.resize(interior, (320, 320)))
            minimo_absoluto, minimo_relativo = INNER_GRID_MIN_CHECKER_GAIN
            if depois >= antes + minimo_absoluto and depois >= antes * minimo_relativo:
                return x0 + ix0, y0 + iy0, max(1, min(ix1 - ix0, iy1 - iy0))
    if abs(largura - altura) > QUADRATURA_DA_CAIXA * max(largura, altura):
        return None
    return x0, y0, max(1, min(largura, altura))


def _banda_escura(perfil: Sequence[float], minimo: int) -> int:
    """Quantos pixels, a partir da borda do tabuleiro, são moldura escura; 0 quando não há.

    Tolera um filete claro de até 2 px entre a casa e a moldura antes de a moldura começar.
    """
    n = pulo = 0
    for valor in perfil:
        if valor < ESCURO:
            n += 1 + pulo
            pulo = 0
        elif n == 0 and pulo < 3:
            pulo += 1
        else:
            break
    return n if n >= minimo else 0


def faixas_de_rotulos(cinza: np.ndarray, quadrado: tuple[int, int, int]) -> dict[str, list[np.ndarray]]:
    """As quatro faixas em volta do tabuleiro, oito fatias cada, na ordem de leitura.

    `esq`/`dir` de cima para baixo, `baixo`/`cima` da esquerda para a direita. Quando a borda do
    tabuleiro encosta numa moldura escura, a faixa é **só a moldura**: o papel branco de fora
    mudaria a mediana da fatia e, com ela, a polaridade que `_glifo` escolhe -- foi o que fez a
    régua do `Workbook` sumir na primeira versão.
    """
    bx, by, lado = quadrado
    altura, largura = cinza.shape[:2]
    casa = lado / 8.0
    alcance = int(round(LARGURA_DA_FAIXA * casa))
    folga = max(1, int(round(FOLGA_DA_FAIXA * casa)))
    minimo = max(3, int(0.12 * casa))
    filas = [(int(by + i * casa), int(by + (i + 1) * casa)) for i in range(8)]
    colunas = [(int(bx + i * casa), int(bx + (i + 1) * casa)) for i in range(8)]

    def perfil_x(xs: range) -> list[float]:
        return [float(np.median(cinza[by : by + lado, x])) for x in xs if 0 <= x < largura]

    def perfil_y(ys: range) -> list[float]:
        return [float(np.median(cinza[y, bx : bx + lado])) for y in ys if 0 <= y < altura]

    def faixa(a: int, banda: int, para_fora: int) -> tuple[int, int]:
        # `para_fora` é -1 (esquerda/cima) ou +1 (direita/baixo); `a` é a borda do tabuleiro.
        if banda:
            return (a - banda, a) if para_fora < 0 else (a, a + banda)
        return (a - alcance, a - folga) if para_fora < 0 else (a + folga, a + alcance)

    def recorte(ya: int, yb: int, xa: int, xb: int) -> np.ndarray:
        ya, yb = max(0, ya), min(altura, yb)
        xa, xb = max(0, xa), min(largura, xb)
        if yb <= ya or xb <= xa:
            return np.zeros((0, 0), dtype=cinza.dtype)
        return cinza[ya:yb, xa:xb]

    esq = faixa(bx, _banda_escura(perfil_x(range(bx - 1, bx - 1 - alcance, -1)), minimo), -1)
    dir_ = faixa(bx + lado, _banda_escura(perfil_x(range(bx + lado, bx + lado + alcance)), minimo), +1)
    baixo = faixa(by + lado, _banda_escura(perfil_y(range(by + lado, by + lado + alcance)), minimo), +1)
    cima = faixa(by, _banda_escura(perfil_y(range(by - 1, by - 1 - alcance, -1)), minimo), -1)
    return {
        "esq": [recorte(ya, yb, *esq) for ya, yb in filas],
        "dir": [recorte(ya, yb, *dir_) for ya, yb in filas],
        "baixo": [recorte(*baixo, xa, xb) for xa, xb in colunas],
        "cima": [recorte(*cima, xa, xb) for xa, xb in colunas],
    }


def _glifo(fatia: np.ndarray) -> np.ndarray | None:
    """O glifo da fatia em tinta escura sobre claro, no bbox apertado; `None` sem tinta.

    O bbox apertado é o preparo do treino do classificador de glifos (`leitor._classificar`).
    Componente que atravessa a fatia é traço de moldura; componente que encosta na borda é pedaço
    de outra coisa (a casa vizinha, a legenda) -- nenhum dos dois é rótulo.
    """
    if fatia.size == 0 or min(fatia.shape[:2]) < 4:
        return None
    cinza = fatia
    fundo = float(np.median(cinza))
    if fundo < 128:  # rótulo claro na moldura escura
        cinza = 255 - cinza
        fundo = 255.0 - fundo
    contraste = fundo - float(cinza.min())
    if contraste < CONTRASTE_MINIMO:
        return None
    tinta = (cinza < fundo - contraste * 0.5).astype(np.uint8)
    n, rotulos, stats, _ = cv2.connectedComponentsWithStats(tinta, connectivity=8)
    altura, largura = tinta.shape
    manter = np.zeros_like(tinta)
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if area < 3 or w >= 0.9 * largura or h >= 0.9 * altura:
            continue
        if x == 0 or y == 0 or x + w >= largura or y + h >= altura:
            continue
        manter[rotulos == i] = 1
    ys, xs = np.nonzero(manter)
    if ys.size == 0 or ys.max() - ys.min() + 1 < 4:
        return None
    y0, y1 = max(0, int(ys.min()) - 1), int(ys.max()) + 2
    x0, x1 = max(0, int(xs.min()) - 1), int(xs.max()) + 2
    return np.ascontiguousarray(cinza[y0:y1, x0:x1])


def _probabilidades_restritas(probs: np.ndarray, classes: Sequence[str], alvo: str) -> np.ndarray:
    """As probabilidades renormalizadas sobre as oito classes de `alvo`, `(n, 8)`.

    Letra soma a minúscula e a maiúscula: o ChessBase imprime ``A..H``, o `Catastrophes 1` imprime
    ``a..h``, e para a régua as duas dizem a mesma coluna.
    """
    indice = {ch: i for i, ch in enumerate(classes)}
    colunas = []
    for ch in alvo:
        p = probs[:, indice[ch]].astype(np.float64) if ch in indice else np.zeros(len(probs))
        maiuscula = ch.upper()
        if maiuscula != ch and maiuscula in indice:
            p = p + probs[:, indice[maiuscula]]
        colunas.append(p)
    matriz = np.stack(colunas, axis=1) + 1e-6
    return matriz / matriz.sum(axis=1, keepdims=True)


def ler_coordenadas(
    imagem_rgb: np.ndarray,
    caixa: tuple[float, float, float, float],
    leitor: LeitorDeGlifos | None = None,
) -> LeituraDasCoordenadas:
    """A votação das faixas de rótulos em volta do tabuleiro que está em `caixa` (pixels).

    `leitor=None` usa o classificador de glifos instalado, e só o carrega quando alguma faixa tem
    glifos bastantes para votar: a página sem régua nenhuma, que é a maioria do acervo, não paga o
    `torch`. Sem classificador instalado, a leitura volta vazia e cala.
    """
    cinza = cv2.cvtColor(imagem_rgb, cv2.COLOR_RGB2GRAY) if imagem_rgb.ndim == 3 else imagem_rgb
    quadrado = quadrado_do_tabuleiro(imagem_rgb, caixa)
    if quadrado is None:
        return LeituraDasCoordenadas()
    candidatas: dict[str, list[tuple[int, np.ndarray]]] = {}
    for nome, fatias in faixas_de_rotulos(cinza, quadrado).items():
        glifos = [(i, g) for i, fatia in enumerate(fatias) if (g := _glifo(fatia)) is not None]
        if len(glifos) >= MINIMO_DE_ROTULOS:
            candidatas[nome] = glifos
    if not candidatas:
        return LeituraDasCoordenadas()
    if leitor is None:
        leitor = _leitor_padrao()
        if leitor is None:
            return LeituraDasCoordenadas()

    por_faixa: dict[str, float] = {}
    rotulos = 0
    for nome, glifos in candidatas.items():
        lateral = nome in ("esq", "dir")
        probs = leitor.probabilidades([g for _, g in glifos])
        log_p = np.log(_probabilidades_restritas(probs, leitor.classes, FILAS if lateral else COLUNAS))
        brancas = pretas = 0.0
        for k, (i, _) in enumerate(glifos):
            # Brancas: a fila de cima é a 8 e a coluna da esquerda é a `a`. Pretas: o espelho.
            certo_brancas, certo_pretas = (7 - i, i) if lateral else (i, 7 - i)
            brancas += float(log_p[k, certo_brancas])
            pretas += float(log_p[k, certo_pretas])
        por_faixa[nome] = brancas - pretas
        rotulos += len(glifos)
    return LeituraDasCoordenadas(por_faixa=por_faixa, rotulos=rotulos)


def coordenadas_da_imagem(
    page: fitz.Page,
    bbox: tuple[float, float, float, float],
    *,
    leitor: LeitorDeGlifos | None = None,
) -> BoardCoordinates | None:
    """As coordenadas que a régua impressa **na imagem** sustenta, ou `None` quando ela cala.

    `bbox` é a caixa do diagrama em pontos do PDF, a mesma que `board_coordinates_for` recebe;
    `leitor` é o de `ler_coordenadas`.

    O `BoardCoordinates` devolvido traz as **sequências da hipótese vencedora** -- ``8..1`` ou
    ``1..8``, ``a..h`` ou ``h..a`` --, uma por eixo que votou, e não o argmax de cada glifo: é a
    hipótese que a leitura sustenta, e o argmax de rótulo de 7 px seria uma sequência que
    `BoardCoordinates.white_point_of_view` recusaria por não ser monótona.
    """
    import fitz

    from .pdf_text import ERROS_DO_PDF

    x0, y0, x1, y1 = bbox
    lado = max(x1 - x0, y1 - y0)
    if lado <= 0:
        return None
    regiao = fitz.Rect(x0 - ANEL * lado, y0 - ANEL * lado, x1 + ANEL * lado, y1 + ANEL * lado) & page.rect
    if regiao.is_empty:
        return None
    try:
        pix = page.get_pixmap(clip=regiao, dpi=max(36, int(round(72.0 * LADO_ALVO_PX / lado))), alpha=False)
    except ERROS_DO_PDF as exc:  # recurso quebrado na página não derruba a leitura
        logger.warning("Coordenadas da imagem: falha ao renderizar %s: %s", tuple(regiao), exc)
        return None
    if pix.width < 16 or pix.height < 16:
        return None
    imagem = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n)[:, :, :3]
    escala = pix.width / regiao.width
    caixa = ((x0 - regiao.x0) * escala, (y0 - regiao.y0) * escala, (x1 - regiao.x0) * escala, (y1 - regiao.y0) * escala)
    leitura = ler_coordenadas(imagem, caixa, leitor)
    brancas = leitura.ponto_de_vista_das_brancas
    if brancas is None:
        return None
    filas = tuple(range(8, 0, -1)) if brancas else tuple(range(1, 9))
    colunas = tuple(COLUNAS) if brancas else tuple(reversed(COLUNAS))
    votou_fila = any(nome in leitura.por_faixa for nome in ("esq", "dir"))
    votou_coluna = any(nome in leitura.por_faixa for nome in ("baixo", "cima"))
    return BoardCoordinates(
        ranks_top_to_bottom=filas if votou_fila else (),
        files_left_to_right=colunas if votou_coluna else (),
    )
