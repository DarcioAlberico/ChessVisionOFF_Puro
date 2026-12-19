"""As marcas dos diagramas abertos no Resultado: em memória até a amostra existir, e depois no disco.

O que o painel faz com isto -- a paleta, o clique, o Salvar -- é de `tests/test_qt_painel_de_resultado.py`.
Aqui fica a decisão sem janela: onde a marca de cada diagrama está, e com que chave ela vai para o
`anotacoes.json`.
"""

from __future__ import annotations

import gc
import unittest
from pathlib import Path

from ambiente_de_teste import pasta_temporaria

from chess_diagram_ocr import marcas_de_casa as mc
from chess_diagram_ocr.ui.marcas_do_editor import MarcasDoEditor

ESTRELA_EM_F6 = mc.MarcasDoDiagrama(casas={"f6": mc.ESTRELA_PRETA})
X_EM_C6 = mc.MarcasDoDiagrama(casas={"c6": mc.X})


class _Diagrama:
    """Um diagrama qualquer: o registro só olha a identidade do objeto."""


class MarcasDoEditorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.pasta = pasta_temporaria(self)
        self.arquivo = self.pasta / "marcas" / "anotacoes.json"
        self.anotacoes = MarcasDoEditor(self.arquivo)
        self.item = _Diagrama()

    def png(self, nome: str = "board_1.png", conteudo: bytes = b"png 1") -> Path:
        caminho = self.pasta / "samples" / nome
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(conteudo)
        return caminho

    def gravado(self, chave: str) -> dict[str, object] | None:
        return mc.ArquivoDeMarcas(self.arquivo).entrada(chave)

    # ------------------------------------------------------------------ antes da amostra

    def test_sem_amostra_a_marca_fica_em_memoria(self) -> None:
        """Um diagrama de página não tem imagem até o Salvar: não há chave para gravar."""
        self.assertFalse(self.anotacoes.por_gravar(self.item), "sem marca não há o que perder")
        self.assertFalse(self.anotacoes.mudar(self.item, ESTRELA_EM_F6))
        self.assertTrue(self.anotacoes.por_gravar(self.item))
        self.assertEqual(self.anotacoes.marcas_de(self.item), ESTRELA_EM_F6)
        self.assertFalse(self.anotacoes.no_disco(self.item))
        self.assertFalse(self.arquivo.exists())
        self.anotacoes.mudar(self.item, mc.MarcasDoDiagrama())
        self.assertFalse(self.anotacoes.por_gravar(self.item), "a marca tirada também não é trabalho")

    def test_salvar_leva_a_marca_pela_imagem_da_amostra(self) -> None:
        self.anotacoes.mudar(self.item, ESTRELA_EM_F6)
        png = self.png()
        self.assertTrue(self.anotacoes.gravou_amostra(self.item, png, livro="Caldeira.pdf"))
        self.assertFalse(self.anotacoes.por_gravar(self.item), "gravada, ela já não se perde")
        entrada = self.gravado(mc.chave_da_imagem(png))
        assert entrada is not None
        self.assertEqual(entrada["casas"], {"f6": mc.ESTRELA_PRETA})
        self.assertEqual((entrada["amostra"], entrada["livro"]), ("board_1.png", "Caldeira.pdf"))
        self.assertTrue(self.anotacoes.no_disco(self.item))

    def test_amostra_sem_marca_nao_escreve_mas_a_proxima_anotacao_vai_direto(self) -> None:
        """Sem entrada é "ninguém anotou"; gravar uma vazia diria "anotado, sem marca"."""
        png = self.png()
        self.assertFalse(self.anotacoes.gravou_amostra(self.item, png))
        self.assertFalse(self.arquivo.exists())

        self.assertTrue(self.anotacoes.mudar(self.item, X_EM_C6))
        self.assertEqual(mc.ArquivoDeMarcas(self.arquivo).marcas_de(mc.chave_da_imagem(png)), X_EM_C6)
        self.assertTrue(self.anotacoes.mudar(self.item, mc.MarcasDoDiagrama()))
        self.assertIsNone(self.gravado(mc.chave_da_imagem(png)), "tirar a última marca devolve a 'ninguém anotou'")

    def test_amostra_ilegivel_com_marca_sobe_o_erro(self) -> None:
        """A marca existe e não tem para onde ir: quem chama precisa dizer à pessoa."""
        sumida = self.pasta / "samples" / "nao-existe.png"
        self.assertFalse(self.anotacoes.gravou_amostra(_Diagrama(), sumida), "sem marca não há o que perder")
        self.anotacoes.mudar(self.item, ESTRELA_EM_F6)
        with self.assertRaises(OSError):
            self.anotacoes.gravou_amostra(self.item, sumida)
        self.assertEqual(self.anotacoes.marcas_de(self.item), ESTRELA_EM_F6, "a marca ficou em memória")

    # ------------------------------------------------------------------ de quem é a marca

    def test_a_marca_e_do_objeto_e_nao_do_conteudo(self) -> None:
        """Uma página lida de novo é outro diagrama, e pode ter achado os diagramas noutra ordem."""
        self.anotacoes.mudar(self.item, ESTRELA_EM_F6)
        self.assertTrue(self.anotacoes.marcas_de(_Diagrama()).vazia)

    def test_diagrama_que_morre_sai_do_registro(self) -> None:
        """A referência é fraca: prender o diagrama prenderia o recorte dele a sessão inteira."""
        self.anotacoes.mudar(self.item, ESTRELA_EM_F6)
        self.assertEqual(len(self.anotacoes._por_item), 1)
        del self.item
        gc.collect()
        self.assertEqual(self.anotacoes._por_item, {})

    # ------------------------------------------------------------------ amostra do dataset

    def test_amostra_aberta_traz_a_marca_gravada_pela_imagem(self) -> None:
        png = self.png()
        mc.ArquivoDeMarcas(self.arquivo).gravar(mc.chave_da_imagem(png), ESTRELA_EM_F6, amostra=png.name)
        self.assertEqual(self.anotacoes.abrir_amostra(self.item, png, nome=png.name), ESTRELA_EM_F6)
        self.assertTrue(self.anotacoes.no_disco(self.item))

    def test_amostra_importada_acha_a_marca_pelo_nome_e_grava_na_mesma_entrada(self) -> None:
        """A importação anota pela imagem de origem e liga a amostra depois (`vincular_amostra`)."""
        png = self.png()
        mc.ArquivoDeMarcas(self.arquivo).gravar("hash-da-origem", ESTRELA_EM_F6, amostra=png.name)
        self.assertEqual(self.anotacoes.abrir_amostra(self.item, png, nome=png.name), ESTRELA_EM_F6)

        self.anotacoes.mudar(self.item, X_EM_C6)
        self.assertEqual(mc.ArquivoDeMarcas(self.arquivo).marcas_de("hash-da-origem"), X_EM_C6)
        self.assertIsNone(self.gravado(mc.chave_da_imagem(png)), "a mesma marca em duas entradas")

    def test_amostra_sem_anotacao_abre_vazia_e_ja_com_chave(self) -> None:
        png = self.png()
        self.assertTrue(self.anotacoes.abrir_amostra(self.item, png, nome=png.name).vazia)
        self.assertTrue(self.anotacoes.no_disco(self.item))

    # ------------------------------------------------------------------ arquivo estragado

    def test_arquivo_ilegivel_desliga_a_anotacao_e_fica_como_esta(self) -> None:
        """A anotação é trabalho manual: tratar o arquivo estragado como vazio apagaria tudo."""
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        self.arquivo.write_bytes(b"{ isto nao e json")
        with self.assertLogs("chess_diagram_ocr.ui.marcas_do_editor", level="WARNING"):
            anotacoes = MarcasDoEditor(self.arquivo)
        self.assertIn("ilegível", anotacoes.erro)

        self.assertFalse(anotacoes.mudar(self.item, ESTRELA_EM_F6))
        self.assertFalse(anotacoes.gravou_amostra(self.item, self.png()))
        self.assertEqual(self.arquivo.read_bytes(), b"{ isto nao e json")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
