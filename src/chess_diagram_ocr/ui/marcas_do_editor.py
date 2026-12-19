"""As marcas impressas dos diagramas abertos no Resultado: onde cada uma está até a amostra existir.

O `anotacoes.json` (`marcas_de_casa.ArquivoDeMarcas`) guarda as marcas **pela imagem**, e a imagem
de um diagrama lido de uma página só passa a existir no Salvar: é o PNG da amostra em `samples/`.
Até lá a marca fica aqui, presa ao diagrama, e vai para o disco junto com a amostra. Depois disso
-- e na amostra do dataset aberta pela aba Dataset, que já nasce com PNG -- cada anotação vai
direto para o disco, como na conferência da importação.

**A chave é a da amostra.** Na importação ela é o SHA-256 da imagem de origem; aqui não há imagem
de origem, há a página do PDF, e o que o dataset de marcas vai ler é o PNG. A amostra que a
importação gravou fica achável pelo nome (`amostra`), e é por ele que abrir pela aba Dataset uma
amostra importada mostra a marca anotada na conferência.

**Presa ao objeto do diagrama, e não ao número dele na página.** O cache de páginas do Resultado
guarda os mesmos objetos por referência, então voltar à página traz as marcas junto; uma página
lida de novo é outro diagrama, e não herda a marca da leitura anterior, que podia ter achado os
diagramas em outra ordem. A referência é **fraca**: guardar o diagrama prenderia o recorte dele
na memória por toda a sessão, um por amostra salva.

Sem Qt: onde a marca está é afirmável sem janela.
"""

from __future__ import annotations

import logging
import weakref
from dataclasses import dataclass, field
from pathlib import Path

from chess_diagram_ocr import marcas_de_casa as mc
from chess_diagram_ocr.ui.editor_model import DiagramState

logger = logging.getLogger(__name__)

__all__ = ["EstadoComMarcas", "MarcasDoEditor"]


@dataclass(frozen=True)
class EstadoComMarcas:
    """O passo da pilha de desfazer do Resultado: o estado do diagrama **e as marcas dele**.

    `DiagramState` é do modelo do editor, que não conhece marca; as marcas moram aqui. A pilha
    (`ui/historico.Historico`) só pede `==`, e o par compara as duas metades -- então pôr ou tirar
    uma marca entra na pilha como pôr ou tirar uma peça, e o `Ctrl+Z` desfaz as duas coisas.
    """

    diagrama: DiagramState = field(default_factory=DiagramState)
    marcas: mc.MarcasDoDiagrama = field(default_factory=mc.MarcasDoDiagrama)


@dataclass
class _Registro:
    referencia: weakref.ref[object]
    marcas: mc.MarcasDoDiagrama
    chave: str = ""
    """O SHA-256 da imagem no `anotacoes.json`. Vazio: a amostra ainda não existe."""
    amostra: str = ""
    livro: str = ""


class MarcasDoEditor:
    """As marcas de cada diagrama aberto, e se elas já estão no disco."""

    def __init__(self, caminho: Path | str) -> None:
        self.caminho = Path(caminho)
        self._por_item: dict[int, _Registro] = {}
        self.erro = ""
        """Por que não dá para anotar. Arquivo ilegível desliga a anotação e fica como está."""
        try:
            mc.ArquivoDeMarcas(self.caminho)
        except ValueError as exc:
            logger.warning("%s", exc)
            self.erro = str(exc)

    # ------------------------------------------------------------------------------ consulta

    def _registro(self, item: object) -> _Registro | None:
        registro = self._por_item.get(id(item))
        if registro is None or registro.referencia() is not item:
            return None
        return registro

    def _registrar(self, item: object) -> _Registro:
        registro = self._registro(item)
        if registro is not None:
            return registro
        chave_do_item = id(item)

        def morreu(referencia: weakref.ref[object]) -> None:
            atual = self._por_item.get(chave_do_item)
            if atual is not None and atual.referencia is referencia:
                del self._por_item[chave_do_item]

        registro = _Registro(weakref.ref(item, morreu), mc.MarcasDoDiagrama())
        self._por_item[chave_do_item] = registro
        return registro

    def marcas_de(self, item: object) -> mc.MarcasDoDiagrama:
        registro = self._registro(item)
        return mc.MarcasDoDiagrama() if registro is None else registro.marcas

    def no_disco(self, item: object) -> bool:
        """Se a anotação deste diagrama já vai para o disco a cada gesto (a amostra existe)."""
        registro = self._registro(item)
        return registro is not None and bool(registro.chave)

    def por_gravar(self, item: object) -> bool:
        """Se há marca neste diagrama que só existe aqui: fechar ou largar a página a perde."""
        registro = self._registro(item)
        return registro is not None and not registro.chave and not registro.marcas.vazia

    # ------------------------------------------------------------------------------ mudança

    def mudar(self, item: object, marcas: mc.MarcasDoDiagrama) -> bool:
        """Guarda as marcas do diagrama. Devolve se elas foram para o disco agora.

        Sem amostra elas ficam aqui até o Salvar. A falha de gravação sobe (`OSError` ou
        `ValueError`), com a marca já guardada em memória: quem chama diz à pessoa.
        """
        registro = self._registrar(item)
        registro.marcas = marcas
        if not registro.chave or self.erro:
            return False
        self._gravar(registro)
        return True

    def gravou_amostra(self, item: object, png: Path | str, *, livro: str = "") -> bool:
        """A amostra deste diagrama foi gravada: a partir daqui a marca tem chave.

        Devolve se havia marca e ela foi para o disco. Sem marca nenhuma nada é escrito -- sem
        entrada quer dizer "ninguém anotou" --, mas a chave fica, e a próxima anotação já vai.
        """
        caminho = Path(png)
        registro = self._registrar(item)
        try:
            registro.chave = mc.chave_da_imagem(caminho)
        except OSError as exc:
            if registro.marcas.vazia:
                logger.debug("Sem chave de marcas para %s: %s", caminho, exc)
                return False
            raise
        registro.amostra = caminho.name
        registro.livro = livro or registro.livro
        if registro.marcas.vazia or self.erro:
            return False
        self._gravar(registro)
        return True

    def abrir_amostra(self, item: object, png: Path | str, *, nome: str = "", livro: str = "") -> mc.MarcasDoDiagrama:
        """Uma amostra do dataset aberta para corrigir: a chave já existe, e a marca vem do disco.

        Procura pela imagem e, sem achar, pelo nome da amostra -- a importação anota pela imagem
        de origem e liga a amostra depois (`vincular_amostra`). Relê o arquivo: a conferência da
        importação pode tê-lo escrito com o Resultado aberto.
        """
        caminho = Path(png)
        registro = self._registrar(item)
        registro.amostra = nome or caminho.name
        registro.livro = livro or registro.livro
        if self.erro:
            return registro.marcas
        arquivo = mc.ArquivoDeMarcas(self.caminho)
        chave = mc.chave_da_imagem(caminho)
        if arquivo.entrada(chave) is None:
            chave = arquivo.chave_da_amostra(registro.amostra) or chave
        registro.chave = chave
        registro.marcas = arquivo.marcas_de(chave)
        return registro.marcas

    def _gravar(self, registro: _Registro) -> None:
        mc.ArquivoDeMarcas(self.caminho).gravar(
            registro.chave, registro.marcas, livro=registro.livro, amostra=registro.amostra
        )
