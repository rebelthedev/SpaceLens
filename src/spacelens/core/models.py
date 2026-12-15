"""Modelos de dados do SpaceLens.

São classes simples que só GUARDAM informação (não desenham nada e não
acessam o disco). A interface e os serviços trocam dados usando estas classes.
"""

from dataclasses import dataclass, field


@dataclass(slots=True)
class StorageNode:
    """Um item analisado: uma pasta (com filhos) ou um arquivo (sem filhos).

    `slots=True` deixa cada objeto bem menor na memória — importante porque
    uma análise de disco inteiro cria centenas de milhares deles.
    """

    name: str
    size: int  # tamanho em bytes (para pastas: soma de tudo que há dentro)
    path: str = ""
    # Arquivos usam a tupla vazia (compartilhada) em vez de uma lista nova: economiza memória.
    children: list["StorageNode"] | tuple = ()
    is_dir: bool = False  # True para pastas, mesmo vazias

    @property
    def is_folder(self) -> bool:
        return self.is_dir or bool(self.children)

    def largest_children(self) -> list["StorageNode"]:
        """Filhos com tamanho maior que zero, do maior para o menor."""
        return sorted((c for c in self.children if c.size > 0), key=lambda c: c.size, reverse=True)


@dataclass(frozen=True)
class RankedItem:
    """Um item da lista de "maiores": caminho completo e tamanho."""

    path: str
    size: int


@dataclass(frozen=True)
class ScanIssue:
    """Um arquivo ou pasta que não pôde ser lido (ex.: sem permissão)."""

    path: str
    reason: str


@dataclass
class AnalysisResult:
    """O resultado de uma análise completa (produzido por `core/scanner.py`)."""

    root: StorageNode
    file_count: int
    folder_count: int
    largest_files: list[RankedItem] = field(default_factory=list)
    largest_folders: list[RankedItem] = field(default_factory=list)
    issues: list[ScanIssue] = field(default_factory=list)  # amostra dos erros (limitada)
    issue_count: int = 0          # total de itens que não puderam ser lidos
    skipped_links: int = 0        # links simbólicos / junções não seguidos
    skipped_hidden: int = 0       # itens ocultos ignorados (conforme preferência)
    duration: float = 0.0         # segundos
    # Tipo predominante de cada pasta ({id(pasta): categoria}), calculado na
    # thread da análise para o treemap não precisar percorrer a árvore de novo.
    folder_categories: dict = field(default_factory=dict, repr=False)

    @property
    def total_size(self) -> int:
        return self.root.size


@dataclass(frozen=True)
class DiskUsage:
    """Espaço de uma unidade de armazenamento, em bytes."""

    path: str
    total: int
    used: int
    free: int

    @property
    def percent_used(self) -> float:
        return (self.used / self.total * 100) if self.total else 0.0
