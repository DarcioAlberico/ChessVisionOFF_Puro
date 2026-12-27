"""As posições que a pessoa salvou e o livro da suíte ainda não recebeu.

**O defeito (2026-12-26).** Salvar um diagrama grava a amostra no `labels.csv` e registra a decisão
na suíte, que a aplica ao exportar (`qt/decisoes_de_diagrama.py`). Mas o Python do tronco não enxerga
a suíte: a decisão virava uma linha de log, e o EPUB saía com a leitura da máquina. Eram 3.444
posições salvas em 29 livros, e nenhuma decisão registrada.

**O que se guarda.** Sem a suíte ao alcance, a decisão fica em `data/posicoes_do_livro.json`, com
os mesmos campos do contrato dela (`caissa.ocr.diagram_decisions.DiagramDecision`). A primeira janela
que enxerga a suíte a entrega antes de exportar ou importar o livro, e ela sai daqui.

**As de antes** (`recuperar`). O `labels.csv` diz o livro, a página e o número do diagrama, mas não o
lugar dele, e o número muda com o detector. O recorte salvo diz: detectada de novo a página, ele é
igual pixel a pixel ao diagrama de onde saiu. O que não é igual a nenhum -- outro volume com o mesmo
nome, detector que mudou o corte -- fica de fora, e é contado.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePath
from typing import TypedDict, cast

import cv2
import numpy as np

from . import config
from .arquivo_do_dono import Leitura, conferir_versao_exata, gravar_json, ler
from .atomic_io import read_image
from .labels import DatasetEntry
from .mesmo_lugar import MESMO_LUGAR, sobreposicao

logger = logging.getLogger(__name__)

__all__ = ["Recuperadas", "caminho_padrao", "entregar", "guardar", "guardadas", "igual_a", "recuperar"]

ESQUEMA = 1

LADO = 96
DIFERENCA_MAXIMA = 1.0
"""Diferença média de cinza, no recorte reduzido, até onde os dois são a mesma imagem. Medido em 22
páginas de três livros: o mesmo diagrama dá 0,0; o vizinho mais parecido, 4,5; outro volume, 26,9."""

SEMELHANCA_MINIMA = 0.75
VANTAGEM_MINIMA = 0.2
"""O corte do recorte que não é idêntico (2026-12-27). Das 297 posições que a igualdade deixava de fora,
157 passam. Em 678 diagramas com vizinho na página, tirado o certo, a regra aceitaria outro em 4."""

FOLGA_DO_RECORTE = 6
"""Quanto o recorte de antes pode estar deslocado do de hoje, em pontos do lado reduzido."""


class Decisao(TypedDict):
    """O `DiagramDecision` da suíte, com o livro ao lado."""

    livro: str
    page_index: int
    rect: list[float]
    fen: str
    side: str
    decided_at: str
    reviewer: str
    source: str


Lugar = tuple[float, float, float, float]
Tarefa = tuple[Path, int, Path, list[DatasetEntry]]
"""O livro, a página (base 0), a pasta das amostras e o que foi salvo dela."""


def caminho_padrao() -> Path:
    """Perguntado por chamada: a suíte de testes desvia o `DATA_DIR`."""
    return config.DATA_DIR / "posicoes_do_livro.json"


def _nome(livro: object) -> str:
    """O nome sem extensão, que é como a suíte nomeia o arquivo de decisões do livro."""
    return PurePath(str(livro).replace("\\", "/")).stem


def _ler(caminho: Path) -> Leitura[list[Decisao]]:
    def interpretar(texto: str) -> list[Decisao]:
        dados = json.loads(texto)
        conferir_versao_exata(dados, "esquema", ESQUEMA)
        itens = dados["posicoes"]
        if not isinstance(itens, list) or not all(isinstance(i, dict) and "livro" in i for i in itens):
            raise ValueError("a lista de posições não se lê")
        return cast("list[Decisao]", itens)

    return ler(caminho, interpretar, list)


def _gravar(leitura: Leitura[list[Decisao]], itens: Sequence[Decisao]) -> Path:
    return gravar_json(leitura, {"esquema": ESQUEMA, "posicoes": list(itens)}, indent=1)


def _instante(texto: object) -> datetime:
    """O momento da decisão; o que não se lê é o mais antigo de todos, e perde para qualquer outro."""
    try:
        lido = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    except ValueError:
        return datetime.min.replace(tzinfo=timezone.utc)
    return lido if lido.tzinfo else lido.replace(tzinfo=timezone.utc)


def _juntar(itens: Iterable[Decisao], novas: Iterable[Decisao]) -> list[Decisao]:
    """Uma decisão por diagrama: vale a mais nova, venha de que lista vier."""
    por_folha: dict[tuple[str, int], list[Decisao]] = {}
    for nova in (*itens, *novas):
        folha = por_folha.setdefault((_nome(nova["livro"]), int(nova["page_index"])), [])
        iguais = [d for d in folha if sobreposicao(d["rect"], nova["rect"]) >= MESMO_LUGAR]
        if any(_instante(d["decided_at"]) > _instante(nova["decided_at"]) for d in iguais):
            continue
        folha[:] = [d for d in folha if d not in iguais] + [nova]
    return [d for folha in por_folha.values() for d in folha]


def guardar(novas: Iterable[Decisao], *, caminho: Path | None = None) -> Path:
    """Guarda decisões até a suíte aparecer. Levanta `GravacaoRecusada` ou `OSError`, sem perder o arquivo."""
    leitura = _ler(caminho or caminho_padrao())
    return _gravar(leitura, _juntar(leitura.valor, novas))


def guardadas(livro: object | None = None, *, caminho: Path | None = None) -> list[Decisao]:
    itens = _ler(caminho or caminho_padrao()).valor
    return itens if livro is None else [d for d in itens if _nome(d["livro"]) == _nome(livro)]


def entregar(livro: str | Path, gravar: Callable[[Path, list[dict[str, object]]], object], *, caminho: Path | None = None) -> int:
    """Passa à suíte as posições guardadas deste livro e as tira daqui. Devolve quantas.

    Só saem depois que `gravar` voltou: a que falha fica para a próxima vez.
    """
    onde = caminho or caminho_padrao()
    minhas = guardadas(livro, caminho=onde)
    if not minhas:
        return 0
    gravar(Path(livro), [{k: v for k, v in d.items() if k != "livro"} for d in minhas])
    # Relido: outra janela pode ter guardado uma posição enquanto a suíte gravava estas.
    leitura = _ler(onde)
    _gravar(leitura, [d for d in leitura.valor if d not in minhas])
    return len(minhas)


# ------------------------------------------------------------------------------- as de antes


def _reduzida(imagem_rgb: np.ndarray) -> np.ndarray:
    cinza = cv2.cvtColor(imagem_rgb, cv2.COLOR_RGB2GRAY)
    return np.asarray(cv2.resize(cinza, (LADO, LADO), interpolation=cv2.INTER_AREA), dtype=np.float32)


def _sem_o_quadriculado(imagem_rgb: np.ndarray) -> np.ndarray:
    """As peças sem o fundo: tira de cada ponto a mediana dele nas casas da mesma cor.

    Sem isto dois tabuleiros quase vazios se parecem pelo xadrez das casas: 0,815 entre duas posições
    diferentes de *Secrets of Chess Training*, que assim caem a 0,126.
    """
    casas = _reduzida(imagem_rgb).reshape(4, LADO // 4, 4, LADO // 4)
    fundo = np.median(casas, axis=(0, 2), keepdims=True)
    return np.asarray((casas - fundo).reshape(LADO, LADO), dtype=np.float32)


def semelhanca(recorte: np.ndarray, candidato: np.ndarray) -> float:
    """De -1 a 1, na melhor posição do recorte dentro de `FOLGA_DO_RECORTE` pontos do candidato."""
    miolo = _sem_o_quadriculado(recorte)[FOLGA_DO_RECORTE:-FOLGA_DO_RECORTE, FOLGA_DO_RECORTE:-FOLGA_DO_RECORTE]
    return float(cv2.matchTemplate(_sem_o_quadriculado(candidato), miolo, cv2.TM_CCOEFF_NORMED).max())


def igual_a(recorte: np.ndarray, candidatos: Sequence[np.ndarray], numero: int) -> int | None:
    """Qual dos diagramas da página é o recorte salvo, ou `None`.

    Dois diagramas idênticos na mesma folha (a posição repetida na solução) empatam, e aí decide o
    `numero` (base 0) com que ele foi salvo; se nem o número está entre os empatados, não se adivinha.

    Sem nenhum idêntico, o recorte pode ter sido salvo quando o detector cortava a moldura noutro lugar.
    Aí vale o mais parecido, se passar de `SEMELHANCA_MINIMA`, com `VANTAGEM_MINIMA` sobre o segundo, e
    for o do mesmo `numero`: a posição de um lance depois, na mesma página, também se parece.
    """
    alvo = _reduzida(recorte)
    iguais = [i for i, c in enumerate(candidatos) if float(np.abs(alvo - _reduzida(c)).mean()) <= DIFERENCA_MAXIMA]
    if len(iguais) == 1:
        return iguais[0]
    if iguais:
        return numero if numero in iguais else None
    if not 0 <= numero < len(candidatos):
        return None
    notas = [semelhanca(recorte, c) for c in candidatos]
    segunda = max((nota for i, nota in enumerate(notas) if i != numero), default=-1.0)
    aceita = notas[numero] >= SEMELHANCA_MINIMA and notas[numero] - segunda >= VANTAGEM_MINIMA
    return numero if aceita else None


@dataclass
class Recuperadas:
    """O que `recuperar` achou, e o que ficou de fora e por quê."""

    decisoes: list[Decisao] = field(default_factory=list)
    sem_livro: int = 0
    sem_imagem: int = 0
    sem_par: int = 0
    com_erro: int = 0

    def somar(self, outra: Recuperadas) -> None:
        self.decisoes.extend(outra.decisoes)
        self.sem_livro += outra.sem_livro
        self.sem_imagem += outra.sem_imagem
        self.sem_par += outra.sem_par
        self.com_erro += outra.com_erro


def _numero(texto: str) -> int:
    try:
        return int(texto) - 1
    except ValueError:
        return -1


def _da_pagina(
    entradas: Sequence[DatasetEntry], diagramas: Sequence[tuple[np.ndarray, Lugar]], amostras: Path, pagina: int
) -> Recuperadas:
    achadas = Recuperadas()
    for entrada in entradas:
        recorte = read_image(amostras / entrada.filename)
        if recorte is None:
            achadas.sem_imagem += 1
            continue
        qual = igual_a(cv2.cvtColor(recorte, cv2.COLOR_BGR2RGB), [d[0] for d in diagramas], _numero(entrada.source_diagram))
        if qual is None:
            achadas.sem_par += 1
            continue
        achadas.decisoes.append(
            {
                "livro": entrada.source_pdf,
                "page_index": pagina,
                "rect": [float(v) for v in diagramas[qual][1]],
                "fen": entrada.fen,
                "side": entrada.resolved_side_to_move or "w",
                "decided_at": entrada.created_at,
                "reviewer": "",
                "source": "labels.csv",
            }
        )
    return achadas


def _reler(tarefa: Tarefa) -> Recuperadas:
    """Uma página: detecta de novo e casa os recortes. No nível do módulo, para ir a outro processo."""
    from .service import detect_diagrams_in_pdf_page, render_pdf_page

    livro, pagina, amostras, entradas = tarefa
    if not livro.is_file():
        return Recuperadas(sem_livro=len(entradas))
    try:
        diagramas = detect_diagrams_in_pdf_page(livro, pagina, render_pdf_page(livro, pagina))
    except (OSError, RuntimeError, ValueError) as erro:
        logger.warning("%s, página %d: não deu para reler (%s).", livro.name, pagina + 1, erro)
        return Recuperadas(com_erro=len(entradas))
    return _da_pagina(entradas, [(d.board_rgb, d.bbox_pdf) for d in diagramas], amostras, pagina)


def recuperar(
    entradas: Iterable[DatasetEntry],
    *,
    amostras: Path,
    livros: Path,
    mapa: Callable[[Callable[[Tarefa], Recuperadas], list[Tarefa]], Iterable[Recuperadas]] = map,
    andou: Callable[[int, int], object] = lambda _feitas, _total: None,
) -> Recuperadas:
    """Acha na página cada posição já salva no `labels.csv`, pelo recorte. Não grava nada.

    `mapa` é o `map` de quem quer as páginas em vários processos.
    """
    por_pagina: dict[tuple[str, int], list[DatasetEntry]] = {}
    for entrada in entradas:
        pagina = _numero(entrada.source_page)
        if entrada.source_pdf and pagina >= 0:
            nome = PurePath(entrada.source_pdf.replace("\\", "/")).name
            por_pagina.setdefault((nome, pagina), []).append(entrada)
    tarefas = [(livros / nome, pagina, amostras, salvas) for (nome, pagina), salvas in sorted(por_pagina.items())]
    total = Recuperadas()
    for feitas, uma in enumerate(mapa(_reler, tarefas), start=1):
        total.somar(uma)
        andou(feitas, len(tarefas))
    total.decisoes = _juntar([], total.decisoes)
    return total
