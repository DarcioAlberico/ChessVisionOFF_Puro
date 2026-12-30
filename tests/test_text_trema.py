"""O trema contado na imagem: `Kõnig`, `K6nig`, `wahrend` (`text/trema.py`)."""

from __future__ import annotations

import unittest
from unittest import mock

import numpy as np
from glifo_sintetico import C2I, I2C, _linha, _matriz

from chess_diagram_ocr.text import trema
from chess_diagram_ocr.text.boxes import Caixa
from chess_diagram_ocr.text.fronteira import juntar
from chess_diagram_ocr.text.lexico import conhecida

XH = 20.0
LEXICO = frozenset({"konig", "wahrend", "wore", "ware", "uber", "ober", "não"})


def _folha() -> tuple[np.ndarray, np.ndarray]:
    return (np.zeros((140, 400), np.uint8), np.full((140, 400), 255, np.uint8))


def _pinta(folha: tuple[np.ndarray, np.ndarray], y1: int, y2: int, x1: int, x2: int, cinza: int = 0) -> None:
    folha[0][y1:y2, x1:x2] = 255
    folha[1][y1:y2, x1:x2] = cinza


def _marca(folha: tuple[np.ndarray, np.ndarray], c: Caixa, tipo: str) -> None:
    """O corpo da letra embaixo e, em cima, os dois `pontos`, a `barra` deles juntos, o `til` ou o `agudo`."""
    _pinta(folha, c.y2 - 20, c.y2, c.x1, c.x2)
    if tipo == "pontos":
        _pinta(folha, c.y1, c.y1 + 4, c.x1 + 2, c.x1 + 6)
        _pinta(folha, c.y1, c.y1 + 4, c.x1 + 10, c.x1 + 14)
    elif tipo == "barra":
        _pinta(folha, c.y1, c.y1 + 4, c.x1 + 2, c.x1 + 14)
        _pinta(folha, c.y1, c.y1 + 4, c.x1 + 6, c.x1 + 10, cinza=150)
    elif tipo == "til":
        _pinta(folha, c.y1, c.y1 + 4, c.x1 + 2, c.x1 + 14)
    elif tipo == "agudo":
        _pinta(folha, c.y1, c.y1 + 4, c.x1 + 9, c.x1 + 13)
    elif tipo in ("grudados", "til do Minhas 60", "zero"):  # na binária é uma peça só, e só o cinza tem o meio claro
        _pinta(folha, c.y1, c.y2 - 20, c.x1, c.x2, cinza=150)
        for x in {"grudados": (2, 10), "til do Minhas 60": (6, 11), "zero": (2, 10)}[tipo]:
            _pinta(folha, c.y1, c.y1 + 4, c.x1 + x, c.x1 + x + 3)
        if tipo == "zero":  # os lados da letra, contínuos do topo ao pé
            _pinta(folha, c.y1, c.y2, c.x1 + 2, c.x1 + 5)
            _pinta(folha, c.y1, c.y2, c.x1 + 10, c.x1 + 13)


def _ler(palavra: str, k: int, tipo: str, probs: dict[str, float] | None = None, lexico: frozenset[str] = LEXICO) -> str:
    """A palavra com uma marca em cima da letra `k`; `probs` troca o que o modelo disse dela."""
    chars, caixas = _linha([(c, 16, 28 if i == k else 20) for i, c in enumerate(palavra)])
    folha = _folha()
    for i, c in enumerate(caixas):
        _marca(folha, c, tipo if i == k else "")
    m = _matriz(chars)
    if probs:
        m[k] = 1e-5
        for c, p in probs.items():
            m[k, C2I[c]] = p
    lidos = [(c, 0.6) for c in chars]
    return "".join(c for c, _ in trema.corrigir(lidos, m, caixas, I2C, folha[0], folha[1], lexico, xh=XH))


class TremaTests(unittest.TestCase):
    def test_o_til_e_o_seis_viram_trema(self) -> None:
        self.assertEqual(_ler("Kõnig", 1, "pontos"), "König")
        self.assertEqual(_ler("K6nig", 1, "pontos"), "König")
        self.assertEqual(_ler("wahrend", 1, "pontos"), "während")

    def test_os_pontos_que_a_impressao_juntou(self) -> None:
        self.assertEqual(_ler("Kõnig", 1, "barra"), "König")

    def test_os_pontos_que_so_o_cinza_separa(self) -> None:
        self.assertEqual(_ler("Kõnig", 1, "grudados"), "König")
        self.assertEqual(_ler("K6nig", 1, "grudados"), "König")
        with mock.patch.object(trema, "PONTOS_NO_CINZA", False):
            self.assertEqual(_ler("Kõnig", 1, "grudados"), "Kõnig")

    def test_o_que_nao_sao_pontos_no_cinza(self) -> None:
        self.assertEqual(_ler("Kõnig", 1, "til do Minhas 60"), "Kõnig", "os picos do til ficam à direita")
        self.assertEqual(_ler("K0nig", 1, "zero"), "K0nig", "não há vão debaixo do topo do zero")

    def test_o_til_e_o_agudo_ficam(self) -> None:
        for palavra, k in (("peões", 2), ("pãe", 1)):
            self.assertEqual(_ler(palavra, k, "til"), palavra)
        self.assertEqual(_ler("peón", 2, "agudo"), "peón")
        self.assertEqual(_ler("Konig", 1, ""), "Konig", "sem marca não há trema")

    def test_o_til_partido_da_palavra_que_existe(self) -> None:
        self.assertEqual(_ler("não", 1, "pontos"), "não")

    def test_a_vogal_que_forma_palavra(self) -> None:
        """`wõhrend`: o modelo põe o `o` na frente, e só o `a` faz palavra."""
        self.assertEqual(_ler("wõhrend", 1, "pontos", {"õ": 0.5, "a": 0.2}), "während")

    def test_a_vogal_ja_escrita_fica_no_empate(self) -> None:
        self.assertEqual(_ler("ware", 1, "pontos", {"õ": 0.35, "a": 0.26}), "wäre")

    def test_o_a_ja_escrito_que_o_modelo_ve_como_o(self) -> None:
        self.assertEqual(_ler("wahrend", 1, "pontos", {"õ": 0.95, "a": 0.02}), "während")

    def test_o_dicionario_que_trocou_uber_por_ober(self) -> None:
        with mock.patch.dict(trema.VOGAIS, {"ü": "u"}):
            self.assertEqual(_ler("ober", 0, "pontos", {"u": 0.9, "o": 0.01}), "über")

    def test_soma_baixa_pede_o_dicionario(self) -> None:
        self.assertEqual(_ler("iber", 0, "pontos", {"i": 0.8, "u": 0.06}), "über")
        self.assertEqual(_ler("ixer", 0, "pontos", {"i": 0.8, "u": 0.06}), "ixer")

    def test_o_lance_e_o_numero_ficam(self) -> None:
        self.assertEqual(_ler("Rxh6", 3, "pontos"), "Rxh6")
        self.assertEqual(_ler("6", 0, "pontos"), "6")
        self.assertEqual(_ler("6", 0, "pontos", {"6": 0.4, "õ": 0.3}), "ö", "o `K ö n i g` espaçado")

    def test_desligado(self) -> None:
        with mock.patch.object(trema, "LIGADO", False):
            self.assertEqual(_ler("Kõnig", 1, "pontos"), "Kõnig")


class LexicoSemTremaTests(unittest.TestCase):
    def test_a_lista_perdeu_os_tremas(self) -> None:
        self.assertTrue(conhecida("Während,", LEXICO))
        self.assertTrue(conhecida("spöttelnd", frozenset({"spottelnd"})), "a lista alemã não a tem, e outra língua também não")
        for errada in ("pläyer", "mövement", "cömo"):
            self.assertFalse(conhecida(errada, frozenset({"player", "movement", "como"})), errada)
        self.assertFalse(conhecida("wãhrend", LEXICO), "só o trema")
        self.assertFalse(conhecida("nao", LEXICO))

    def test_a_fronteira_junta_a_palavra_com_trema(self) -> None:
        self.assertEqual(juntar("s tärker", frozenset({"starker"})), "stärker")


if __name__ == "__main__":
    unittest.main()
