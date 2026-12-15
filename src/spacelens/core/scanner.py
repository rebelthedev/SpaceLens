"""Motor de análise do SpaceLens: percorre uma pasta e soma os tamanhos reais.

Regras de segurança (o SpaceLens é SOMENTE LEITURA):
- Este módulo só usa `os.scandir` e `stat` — funções que apenas LEEM.
  Nada é aberto para escrita, apagado, movido ou alterado.
- Links simbólicos e junções do Windows NÃO são seguidos: assim a análise
  nunca entra em ciclos nem sai da pasta escolhida pelo usuário.
- Pontos de montagem de outros discos também não são atravessados.
- Um erro em um item (sem permissão, arquivo que sumiu...) não interrompe
  a análise: o item é registrado como "ignorado" e o trabalho continua.

Memória: cada pasta guarda todas as subpastas, mas só os
`MAX_FILES_PER_FOLDER` maiores arquivos; os demais viram um único item
"N arquivos menores" (o total de bytes continua exato).

Este módulo não depende do Qt: a interface recebe o progresso por uma
função de callback e pode cancelar por outra (veja `scan`).
"""

from __future__ import annotations

import heapq
import os
import stat
import time
from dataclasses import dataclass
from typing import Callable

from spacelens.core.models import AnalysisResult, RankedItem, ScanIssue, StorageNode

MAX_FILES_PER_FOLDER = 50   # arquivos individuais guardados por pasta (o resto é agrupado)
TOP_ITEMS = 15              # tamanho das listas "maiores arquivos/pastas"
MAX_ISSUES = 500            # erros guardados em detalhe (o total é sempre contado)
PROGRESS_INTERVAL = 0.1     # segundos entre avisos de progresso
CHECK_EVERY = 256           # entradas processadas entre verificações de cancelamento

_IS_WINDOWS = os.name == "nt"
_LINK_REPARSE_TAGS = {
    getattr(stat, "IO_REPARSE_TAG_SYMLINK", 0xA000000C),
    getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003),  # junções e pontos de montagem
}


class ScanCancelled(Exception):
    """A análise foi interrompida a pedido do usuário."""


class InvalidScanPath(ValueError):
    """O caminho escolhido não existe ou não é uma pasta."""


@dataclass(frozen=True)
class ScanOptions:
    include_hidden: bool = False


@dataclass(frozen=True)
class ScanProgress:
    """Retrato do trabalho feito até agora (enviado durante a análise)."""

    current_path: str
    files: int
    folders: int
    bytes_found: int
    issues: int


# ---- caminhos ---------------------------------------------------------------
def _to_internal(path: str) -> str:
    """No Windows, usa o prefixo \\\\?\\ para aceitar caminhos com mais de 260 caracteres."""
    if not _IS_WINDOWS or path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path[2:]
    return "\\\\?\\" + path


def _to_display(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def _is_hidden(name: str, st: os.stat_result) -> bool:
    if _IS_WINDOWS:
        return bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN)
    return name.startswith(".")


def _is_link(entry: os.DirEntry, st: os.stat_result) -> bool:
    """Link simbólico (qualquer sistema) ou junção/ponto de montagem (Windows)."""
    if entry.is_symlink():
        return True
    if _IS_WINDOWS:
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            # Arquivos do OneDrive também são "reparse points", mas não são links:
            # só pulamos as etiquetas que de fato apontam para outro lugar.
            return getattr(st, "st_reparse_tag", 0) in _LINK_REPARSE_TAGS
    return False


def _reason(error: OSError) -> str:
    if isinstance(error, PermissionError):
        return "Sem permissão de leitura"
    if isinstance(error, FileNotFoundError):
        return "Não encontrado (pode ter sido removido durante a análise)"
    return error.strerror or str(error)


# ---- estrutura de trabalho ---------------------------------------------------
class _Folder:
    """Pasta em processamento: arquivos já somados e subpastas ainda pendentes."""

    __slots__ = ("node", "internal_path", "pending", "files", "files_size", "file_total", "parent")

    def __init__(self, node: StorageNode, internal_path: str, parent: "_Folder | None") -> None:
        self.node = node
        self.internal_path = internal_path
        self.pending: list[tuple[str, str]] = []   # (caminho interno, nome) das subpastas
        self.files: list[StorageNode] = []         # heap mínima dos maiores arquivos
        self.files_size = 0
        self.file_total = 0                        # quantos arquivos a pasta tem (todos)
        self.parent = parent


class _Scan:
    def __init__(self, root: str, options: ScanOptions, on_progress, should_cancel) -> None:
        self.options = options
        self.on_progress = on_progress
        self.should_cancel = should_cancel
        self.files = 0
        self.folders = 0
        self.bytes_found = 0
        self.issues: list[ScanIssue] = []
        self.issue_count = 0
        self.skipped_links = 0
        self.skipped_hidden = 0
        self.top_files: list[tuple[int, int, str]] = []    # heap (tamanho, ordem, caminho)
        self.top_folders: list[tuple[int, int, str]] = []
        self._order = 0
        self._entries_since_check = 0
        self._last_progress = 0.0
        self.root_dev = os.stat(root).st_dev

    # -- utilidades --
    def issue(self, internal_path: str, error: OSError) -> None:
        self.issue_count += 1
        if len(self.issues) < MAX_ISSUES:
            self.issues.append(ScanIssue(_to_display(internal_path), _reason(error)))

    def _push_top(self, heap: list, size: int, path: str) -> None:
        self._order += 1
        item = (size, self._order, path)
        if len(heap) < TOP_ITEMS:
            heapq.heappush(heap, item)
        elif size > heap[0][0]:
            heapq.heapreplace(heap, item)

    def checkpoint(self, current: str, force: bool = False) -> None:
        if self.should_cancel():
            raise ScanCancelled()
        now = time.monotonic()
        if self.on_progress and (force or now - self._last_progress >= PROGRESS_INTERVAL):
            self._last_progress = now
            self.on_progress(ScanProgress(
                _to_display(current), self.files, self.folders, self.bytes_found, self.issue_count,
            ))

    # -- leitura de uma pasta --
    def read_folder(self, folder: _Folder) -> None:
        """Lê as entradas de UMA pasta: soma arquivos e anota subpastas pendentes."""
        try:
            iterator = os.scandir(folder.internal_path)
        except OSError as error:
            self.issue(folder.internal_path, error)
            return
        with iterator:
            while True:
                try:
                    entry = next(iterator)
                except StopIteration:
                    break
                except OSError as error:   # falha no meio da listagem
                    self.issue(folder.internal_path, error)
                    break
                self._entries_since_check += 1
                if self._entries_since_check >= CHECK_EVERY:
                    self._entries_since_check = 0
                    self.checkpoint(folder.internal_path)
                self.read_entry(folder, entry)

    def read_entry(self, folder: _Folder, entry: os.DirEntry) -> None:
        try:
            st = entry.stat(follow_symlinks=False)
        except OSError as error:
            self.issue(entry.path, error)
            return
        if _is_link(entry, st):
            self.skipped_links += 1
            return
        if not self.options.include_hidden and _is_hidden(entry.name, st):
            self.skipped_hidden += 1
            return

        if stat.S_ISDIR(st.st_mode):
            if not _IS_WINDOWS and st.st_dev != self.root_dev:
                self.skipped_links += 1   # outro sistema de arquivos montado aqui
                return
            folder.pending.append((entry.path, entry.name))
        elif stat.S_ISREG(st.st_mode):
            size = st.st_size
            self.files += 1
            self.bytes_found += size
            folder.files_size += size
            folder.file_total += 1
            self._push_top(self.top_files, size, entry.path)
            self._order += 1
            node = StorageNode(entry.name, size)
            if len(folder.files) < MAX_FILES_PER_FOLDER:
                heapq.heappush(folder.files, (size, self._order, node))
            elif size > folder.files[0][0]:
                heapq.heapreplace(folder.files, (size, self._order, node))
        # Outros tipos (dispositivos, pipes, sockets) não ocupam espaço em disco: ignorados.

    # -- fechamento de uma pasta (todas as subpastas prontas) --
    def finish_folder(self, folder: _Folder) -> None:
        node = folder.node
        kept = [item[2] for item in folder.files]
        node.children.extend(kept)
        grouped = folder.file_total - len(kept)
        if grouped > 0:
            rest = folder.files_size - sum(n.size for n in kept)
            node.children.append(StorageNode(f"{grouped} arquivos menores", rest))
        node.size += folder.files_size
        node.children.sort(key=lambda c: c.size, reverse=True)
        if folder.parent is not None:
            folder.parent.node.size += node.size
            self._push_top(self.top_folders, node.size, folder.internal_path)


def scan(
    path: str,
    options: ScanOptions | None = None,
    on_progress: Callable[[ScanProgress], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> AnalysisResult:
    """Analisa `path` (pasta ou unidade) e devolve o resultado completo.

    - `on_progress(ScanProgress)` é chamado no máximo a cada ~0,1 s.
    - `should_cancel()` é consultado com frequência; se devolver True,
      a análise para e `ScanCancelled` é lançada.
    - Lança `InvalidScanPath` se o caminho não existir ou não for uma pasta.
    """
    options = options or ScanOptions()
    should_cancel = should_cancel or (lambda: False)
    if not path or not str(path).strip():
        raise InvalidScanPath("Nenhum caminho foi informado.")
    display_root = os.path.abspath(os.path.expanduser(str(path)))
    if not os.path.isdir(display_root):
        raise InvalidScanPath(f"O caminho não existe ou não é uma pasta: {display_root}")

    started = time.monotonic()
    internal_root = _to_internal(display_root)
    try:
        state = _Scan(internal_root, options, on_progress, should_cancel)
    except OSError as error:
        raise InvalidScanPath(f"Não foi possível acessar {display_root}: {_reason(error)}") from error

    root_name = os.path.basename(display_root.rstrip("\\/")) or display_root
    root_node = StorageNode(root_name, 0, display_root, [], True)
    stack = [_Folder(root_node, internal_root, None)]
    state.read_folder(stack[0])
    state.checkpoint(internal_root, force=True)

    # Percurso em profundidade com pilha explícita (sem recursão: pastas
    # muito profundas não estouram o limite do Python).
    while stack:
        folder = stack[-1]
        if folder.pending:
            child_path, child_name = folder.pending.pop()
            state.folders += 1
            node = StorageNode(child_name, 0, _to_display(child_path), [], True)
            folder.node.children.append(node)
            child = _Folder(node, child_path, folder)
            state.read_folder(child)
            stack.append(child)
            state.checkpoint(child_path)
        else:
            state.finish_folder(folder)
            stack.pop()

    state.checkpoint(internal_root, force=True)
    return AnalysisResult(
        root=root_node,
        file_count=state.files,
        folder_count=state.folders,
        largest_files=_ranked(state.top_files),
        largest_folders=_ranked(state.top_folders),
        issues=state.issues,
        issue_count=state.issue_count,
        skipped_links=state.skipped_links,
        skipped_hidden=state.skipped_hidden,
        duration=time.monotonic() - started,
    )


def _ranked(heap: list[tuple[int, int, str]]) -> list[RankedItem]:
    return [RankedItem(_to_display(p), size) for size, _, p in sorted(heap, key=lambda i: (-i[0], i[1]))]
