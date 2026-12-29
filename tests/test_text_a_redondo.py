"""O `a` de um andar só, lido `o`, `c` ou `G`: `ouf`, `Dcmif`, `hGf` (`text/a_redondo.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

import cv2
import numpy as np
from glifo_sintetico import _linha

from chess_diagram_ocr.text import a_redondo
from chess_diagram_ocr.text.boxes import Caixa

LEXICO = frozenset({"auf", "kann", "punto", "nach", "noch"})
XH = 20.0


def _pinta(cinza: np.ndarray, c: Caixa, forma: str) -> None:
    """`a` é a roda com a haste à direita, `o` só a roda, `c` a roda aberta, e o resto um borrão."""
    if forma not in "aocbm":
        cinza[c.y1 : c.y2, c.x1 : c.x2] = 0
        return
    centro, eixos = ((c.x1 + c.x2 - 1) // 2, (c.y1 + c.y2 - 1) // 2), (c.largura // 2 - 1, c.altura // 2 - 1)
    cv2.ellipse(cinza, centro, eixos, 0, 0, 360, 0, 3)
    if forma == "c":  # as pontas chegam aos cantos, e o meio da borda é vazio
        cinza[c.y1 : c.y1 + 4, c.x2 - 6 : c.x2] = 0
        cinza[c.y2 - 4 : c.y2, c.x2 - 6 : c.x2] = 0
        cinza[c.y1 + 6 : c.y2 - 6, c.x2 - 7 : c.x2] = 255
    elif forma == "b":  # quatro cantos escuros: o borrado
        cinza[c.y1 : c.y2, c.x1 : c.x1 + 3] = 0
        cinza[c.y1 : c.y2, c.x2 - 3 : c.x2] = 0
    elif forma == "m":  # haste clara: a dúvida
        cinza[c.y1 : c.y2, c.x2 - 3 : c.x2] = np.minimum(cinza[c.y1 : c.y2, c.x2 - 3 : c.x2], 165)
    elif forma == "a":
        cinza[c.y1 : c.y2, c.x2 - 3 : c.x2] = 0


def _ler(palavras: str, formas: str, *, altura: int = 20, largura: int = 20, lexico: frozenset[str] = LEXICO) -> str:
    """`formas` diz, letra a letra, o que está impresso; `.` é uma letra qualquer. Espaço separa palavras."""
    itens = []
    for n, (lido, forma) in enumerate(zip(palavras, formas, strict=True)):
        if lido == " ":
            continue
        redonda = forma in "aocbm"
        vao = 14 if palavras[n + 1 : n + 2] == " " else 3
        itens.append((lido, largura if redonda else 18, altura if redonda else 20, vao))
    chars, caixas = _linha([i[:3] for i in itens])
    x = 10
    for n, item in enumerate(itens):  # `_linha` só sabe de um vão
        caixas[n] = Caixa(x, caixas[n].y1, x + item[1], caixas[n].y2)
        x += item[1] + item[3]
    cinza = np.full((160, 1200), 255, np.uint8)
    for c, forma in zip(caixas, formas.replace(" ", ""), strict=True):
        _pinta(cinza, c, forma)
    return "".join(c for c, _ in a_redondo.corrigir([(c, 0.6) for c in chars], caixas, cinza, lexico, xh=XH))


class ARedondoTests(unittest.TestCase):
    def test_a_haste_a_direita_e_um_a(self) -> None:
        for lido in ("ouf", "cuf", "Guf", "0uf"):
            self.assertEqual(_ler(lido, "a.."), "auf")

    def test_sem_dicionario_e_no_lance(self) -> None:
        self.assertEqual(_ler("Do5", ".a."), "Da5")
        self.assertEqual(_ler("xoz", ".a.", lexico=frozenset()), "xaz")

    def test_a_roda_sem_haste_fica(self) -> None:
        self.assertEqual(_ler("noch", ".o.."), "noch", "`nach` existe, e não é o que está impresso")

    def test_o_c_e_aberto(self) -> None:
        self.assertEqual(_ler("Dc5", ".c."), "Dc5")

    def test_a_duvida_pede_um_a_certo_na_linha(self) -> None:
        self.assertEqual(_ler("konn", ".m.."), "konn")
        self.assertEqual(_ler("ouf konn", "a.. .m.."), "aufkann")

    def test_o_borrado_na_linha_do_a(self) -> None:
        self.assertEqual(_ler("konn", ".b.."), "konn")
        self.assertEqual(_ler("ouf konn", "a.. .b.."), "aufkann")
        self.assertEqual(_ler("ouf punto", "a.. ....b"), "aufpunto", "a palavra com `o` existe e com `a` não")

    def test_a_linha_de_a_de_dois_andares(self) -> None:
        """`position` com o `o` manchado: o `a` da mesma linha não tem haste."""
        self.assertEqual(_ler("xoz", ".a."), "xaz")
        self.assertEqual(_ler("xoz ka", ".a. .o"), "xozka")
        self.assertEqual(_ler("xoz ka", ".a. .a"), "xazka")

    def test_um_sozinho_nao_desfaz_palavra(self) -> None:
        self.assertEqual(_ler("punto", "....a"), "punto")
        self.assertEqual(_ler("punto ouf", "....a a.."), "puntaauf")

    def test_um_sozinho_de_haste_fraca(self) -> None:
        """`op`, no Kmoch, em que nem `op` nem `ap` está no dicionário."""
        with mock.patch.object(a_redondo, "SOZINHO", 2.0):
            self.assertEqual(_ler("xoz", ".a."), "xoz")
            self.assertEqual(_ler("ouf", "a.."), "auf")
            self.assertEqual(_ler("xoz ouf", ".a. a.."), "xazauf")

    def test_o_papel_cinza(self) -> None:
        """`overen`, no Kmoch: o papel escurece os quatro cantos por igual, e não é haste."""
        for forma, certa in (("o", False), ("a", True)):
            cinza = np.full((60, 60), 255, np.uint8)
            _pinta(cinza, Caixa(10, 20, 30, 40), forma)
            cinza = (90 + cinza.astype(np.float32) * 120 / 255).astype(np.uint8)
            self.assertIs(a_redondo.tem_haste(Caixa(10, 20, 30, 40), cinza, xh=XH), certa)

    def test_fora_do_tamanho(self) -> None:
        self.assertEqual(_ler("ouf", "a..", altura=28), "ouf")
        self.assertEqual(_ler("ouf", "a..", largura=32), "ouf")

    def test_desligado(self) -> None:
        with mock.patch.object(a_redondo, "LIGADO", False):
            self.assertEqual(_ler("ouf", "a.."), "ouf")

    def test_o_corpo_debaixo_do_trema(self) -> None:
        for forma, espera in (("a", True), ("o", False)):
            cinza = np.full((60, 60), 255, np.uint8)
            _pinta(cinza, Caixa(10, 20, 30, 40), forma)
            cinza[10:14, 12:16] = cinza[10:14, 22:26] = 0
            self.assertIs(a_redondo.tem_haste(Caixa(10, 10, 30, 40), cinza, xh=XH), espera)


if __name__ == "__main__":
    unittest.main()
