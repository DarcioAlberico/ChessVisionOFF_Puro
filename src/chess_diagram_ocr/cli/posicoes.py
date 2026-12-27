"""`cvoff-posicoes`: leva ao livro da suíte as posições que já estavam salvas no `labels.csv`.

Reabre cada página com posição salva, acha o diagrama pelo recorte e guarda a posição em
`data/posicoes_do_livro.json`. A exportação do livro a entrega à suíte (`posicoes_do_livro.py`).
Rodar de novo não duplica nada, e a posição salva depois na janela vence a daqui.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor

from .. import posicoes_do_livro
from ..labels import LabelStore
from ..logging_setup import configure_logging, default_log_file
from . import add_dataset_arguments, add_pdf_dir_argument, add_verbose, cli_errors


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Leva ao livro exportado as posições já salvas no labels.csv.")
    add_dataset_arguments(parser, splits=False)
    add_pdf_dir_argument(parser)
    parser.add_argument("--livro", default="", help="Só os livros com este trecho no nome.")
    parser.add_argument("--processos", type=int, default=2, help="Quantas páginas reler ao mesmo tempo.")
    parser.add_argument("--so-contar", action="store_true", help="Relata o que seria recuperado, sem gravar.")
    add_verbose(parser)
    return parser.parse_args(argv)


def _andou(feitas: int, total: int) -> None:
    if feitas % 50 == 0 or feitas == total:
        print(f"  {feitas} de {total} páginas", flush=True)


@cli_errors
def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    configure_logging(verbose=args.verbose, log_file=default_log_file())
    entradas = [e for e in LabelStore(args.csv).read() if args.livro.lower() in e.source_pdf.lower()]
    with ProcessPoolExecutor(max_workers=max(1, args.processos)) as grupo:
        achadas = posicoes_do_livro.recuperar(
            entradas, amostras=args.samples, livros=args.pdf_dir, mapa=grupo.map, andou=_andou
        )
    print(f"{len(achadas.decisoes)} posições encontradas na página.")
    for quantas, motivo in (
        (achadas.sem_livro, "sem o livro na pasta"),
        (achadas.sem_imagem, "sem a imagem salva"),
        (achadas.sem_par, "com recorte que não é igual a nenhum diagrama da página"),
        (achadas.com_erro, "em página que não deu para reler"),
    ):
        if quantas:
            print(f"  {quantas} de fora: {motivo}.")
    if achadas.decisoes and not args.so_contar:
        print(f"Guardadas em {posicoes_do_livro.guardar(achadas.decisoes)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
